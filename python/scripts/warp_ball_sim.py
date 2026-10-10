"""GPU ball-pit simulation with NVIDIA Warp: sphere-sphere + wall contacts, hash-grid neighbor search.

Kernels must live in a real .py file (not a TD DAT): Warp reads the Python source of each kernel to
generate CUDA code, and inspect.getsource() can't see DAT-backed modules.

Units are "pixels" (box spans +/-500 in x, -500 floor in y, +/-250 in z); scale on output.
Contacts are a spring-dashpot model: stiffness k, damping derived from the coefficient of restitution.
"""
import numpy as np
import warp as wp

wp.config.quiet = True

GRID_DIM = 128
REF_RADIUS = 25.0  # a ball of this radius has mass 1
MAX_SPEED = 4000.0  # px/s cap applied every substep
OUT_CHANNELS = ('x', 'y', 'z', 'scale', 'r', 'g', 'b')


@wp.func
def damping_coef(e: float, k: float, m_eff: float) -> float:
	# dashpot coefficient that gives coefficient of restitution e for a contact with stiffness k
	ln_e = wp.log(wp.clamp(e, 0.01, 1.0))
	zeta = -ln_e / wp.sqrt(wp.pi * wp.pi + ln_e * ln_e)
	return 2.0 * zeta * wp.sqrt(k * m_eff)


@wp.func
def contact_force(n: wp.vec3, overlap: float, vrel: wp.vec3, k: float, c: float, mu: float, ct: float) -> wp.vec3:
	vn = wp.dot(vrel, n)
	fn = wp.max(k * overlap - c * vn, 0.0)  # never pull surfaces together
	vt = vrel - n * vn
	vt_len = wp.length(vt)
	ft = wp.vec3(0.0)
	if vt_len > 1.0e-6:
		ft = -vt / vt_len * wp.min(mu * fn, ct * vt_len)  # Coulomb-capped viscous friction
	return n * fn + ft


@wp.func
def plane_force(xi: wp.vec3, vi: wp.vec3, ri: float, mi: float, n: wp.vec3, d: float, k: float, e: float, mu: float) -> wp.vec3:
	# plane: dot(n, x) + d = 0, n points into the box
	overlap = ri - (wp.dot(n, xi) + d)
	f = wp.vec3(0.0)
	if overlap > 0.0:
		f = contact_force(n, overlap, vi, k, damping_coef(e, k, mi), mu, 2.0 * wp.sqrt(k * mi))
	return f


@wp.func
def obstacle_force(
	xi: wp.vec3, vi: wp.vec3, ri: float, mi: float,
	center: wp.vec3, half: wp.vec3, axis: wp.vec3, speed: float, angle: float,
	k: float, e: float, mu: float,
) -> wp.vec3:
	# sphere vs. kinematic oriented box spinning about axis through its center
	q = wp.quat_from_axis_angle(axis, angle)
	local = wp.quat_rotate_inv(q, xi - center)
	closest = wp.vec3(wp.clamp(local[0], -half[0], half[0]), wp.clamp(local[1], -half[1], half[1]), wp.clamp(local[2], -half[2], half[2]))
	dl = local - closest
	dist = wp.length(dl)
	n_local = wp.vec3(0.0)
	overlap = float(0.0)
	if dist > 1.0e-6:
		n_local = dl / dist
		overlap = ri - dist
	else:
		# center inside the box: push out through the nearest face
		px = half[0] - wp.abs(local[0])
		py = half[1] - wp.abs(local[1])
		pz = half[2] - wp.abs(local[2])
		if px <= py and px <= pz:
			n_local = wp.vec3(wp.sign(local[0]), 0.0, 0.0)
			overlap = ri + px
		elif py <= pz:
			n_local = wp.vec3(0.0, wp.sign(local[1]), 0.0)
			overlap = ri + py
		else:
			n_local = wp.vec3(0.0, 0.0, wp.sign(local[2]))
			overlap = ri + pz
	f = wp.vec3(0.0)
	if overlap > 0.0:
		n = wp.quat_rotate(q, n_local)
		v_surface = wp.cross(axis * speed, (xi - n * ri) - center)  # box surface velocity at the contact point
		f = contact_force(n, overlap, vi - v_surface, k, damping_coef(e, k, mi), mu, 2.0 * wp.sqrt(k * mi))
	return f


@wp.func
def hsv_to_rgb(h: float, s: float, v: float) -> wp.vec3:
	h6 = (h - wp.floor(h)) * 6.0
	r = wp.clamp(wp.abs(h6 - 3.0) - 1.0, 0.0, 1.0)
	g = wp.clamp(2.0 - wp.abs(h6 - 2.0), 0.0, 1.0)
	b = wp.clamp(2.0 - wp.abs(h6 - 4.0), 0.0, 1.0)
	return v * (wp.vec3(1.0) + s * (wp.vec3(r, g, b) - wp.vec3(1.0)))


@wp.kernel
def compute_forces(
	grid: wp.uint64,
	x: wp.array(dtype=wp.vec3),
	v: wp.array(dtype=wp.vec3),
	radius: wp.array(dtype=float),
	mass: wp.array(dtype=float),
	f: wp.array(dtype=wp.vec3),
	max_radius: float,
	k: float,
	e_ball: float,
	mu_ball: float,
	e_wall: float,
	mu_wall: float,
	half_x: float,
	half_z: float,
	floor_y: float,
	obs_count: int,
	obs_center: wp.array(dtype=wp.vec3),
	obs_half: wp.array(dtype=wp.vec3),
	obs_axis: wp.array(dtype=wp.vec3),
	obs_speed: wp.array(dtype=float),
	obs_phase: wp.array(dtype=float),
	t: float,
	turb_strength: float,
	turb_freq: float,
	turb_t: float,
):
	tid = wp.tid()
	i = wp.hash_grid_point_id(grid, tid)
	if i == -1:
		return

	xi = x[i]
	vi = v[i]
	ri = radius[i]
	mi = mass[i]
	force = wp.vec3(0.0)

	query = wp.hash_grid_query(grid, xi, ri + max_radius)
	j = int(0)
	while wp.hash_grid_query_next(query, j):
		if j != i:
			d = xi - x[j]
			dist = wp.length(d)
			overlap = ri + radius[j] - dist
			if overlap > 0.0 and dist > 1.0e-6:
				m_eff = mi * mass[j] / (mi + mass[j])
				force = force + contact_force(d / dist, overlap, vi - v[j], k, damping_coef(e_ball, k, m_eff), mu_ball, 2.0 * wp.sqrt(k * m_eff))

	force = force + plane_force(xi, vi, ri, mi, wp.vec3(0.0, 1.0, 0.0), -floor_y, k, e_wall, mu_wall)
	force = force + plane_force(xi, vi, ri, mi, wp.vec3(1.0, 0.0, 0.0), half_x, k, e_wall, mu_wall)
	force = force + plane_force(xi, vi, ri, mi, wp.vec3(-1.0, 0.0, 0.0), half_x, k, e_wall, mu_wall)
	force = force + plane_force(xi, vi, ri, mi, wp.vec3(0.0, 0.0, 1.0), half_z, k, e_wall, mu_wall)
	force = force + plane_force(xi, vi, ri, mi, wp.vec3(0.0, 0.0, -1.0), half_z, k, e_wall, mu_wall)

	if turb_strength != 0.0:
		# divergence-free swirl, so turbulence stirs without clumping; 4th noise dimension animates it
		p = xi * turb_freq
		force = force + mi * turb_strength * wp.curlnoise(wp.rand_init(1234), wp.vec4(p[0], p[1], p[2], turb_t))
	for b in range(obs_count):
		force = force + obstacle_force(
			xi, vi, ri, mi, obs_center[b], obs_half[b], obs_axis[b], obs_speed[b], obs_phase[b] + obs_speed[b] * t,
			k, e_wall, mu_wall)
	f[i] = force


@wp.kernel
def integrate(
	x: wp.array(dtype=wp.vec3),
	v: wp.array(dtype=wp.vec3),
	f: wp.array(dtype=wp.vec3),
	mass: wp.array(dtype=float),
	gravity: wp.vec3,
	damping: float,
	dt: float,
	max_speed: float,
):
	i = wp.tid()
	vel = (v[i] + (f[i] / mass[i] + gravity) * dt) * damping
	speed = wp.length(vel)
	if speed > max_speed:
		vel = vel * (max_speed / speed)  # a ball squeezed between a paddle tip and the floor can't explode out of the box
	v[i] = vel
	x[i] = x[i] + vel * dt


@wp.kernel
def splash(
	x: wp.array(dtype=wp.vec3),
	v: wp.array(dtype=wp.vec3),
	center: wp.vec3,
	radius: float,
	strength: float,
):
	# one-shot radial velocity kick, quadratic falloff to zero at radius
	i = wp.tid()
	d = x[i] - center
	dist = wp.length(d)
	if dist < radius and dist > 1.0e-3:
		fall = 1.0 - dist / radius
		v[i] = v[i] + d / dist * (strength * fall * fall)


@wp.kernel
def write_output(
	x: wp.array(dtype=wp.vec3),
	v: wp.array(dtype=wp.vec3),
	radius: wp.array(dtype=float),
	hue: wp.array(dtype=float),
	out: wp.array2d(dtype=float),
	scale: float,
	color_mode: int,
	sat: float,
	val: float,
	speed_max: float,
	r_min: float,
	r_max: float,
	hue_cold: float,
):
	i = wp.tid()
	p = x[i] * scale
	out[0, i] = p[0]
	out[1, i] = p[1]
	out[2, i] = p[2]
	out[3, i] = radius[i] * scale

	h = hue[i]
	if color_mode == 1:
		h = hue_cold * (1.0 - wp.min(wp.length(v[i]) / speed_max, 1.0))
	elif color_mode == 2:
		t = float(0.5)
		if r_max > r_min:
			t = (radius[i] - r_min) / (r_max - r_min)
		h = hue_cold * (1.0 - t)
	rgb = hsv_to_rgb(h, sat, val)
	out[4, i] = rgb[0]
	out[5, i] = rgb[1]
	out[6, i] = rgb[2]


class WarpBallSim:
	"""Owns the device arrays and launches the kernels. Host API takes and returns numpy."""

	def __init__(self, half_x=500.0, half_z=250.0, floor_y=-500.0, device=None):
		wp.init()
		self.device = device or ('cuda:0' if wp.is_cuda_available() else 'cpu')
		self.half_x = half_x
		self.half_z = half_z
		self.floor_y = floor_y
		self.grid = wp.HashGrid(GRID_DIM, GRID_DIM, GRID_DIM, device=self.device)
		self.time = 0.0  # sim clock; obstacle angle = phase + speed * time
		self.set_obstacles(np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0))
		self.reset(np.zeros((0, 3)), np.zeros(0))

	def set_obstacles(self, centers, half_extents, axes, speeds):
		"""Kinematic boxes spinning about axes (unit vectors) through their centers at speeds (rad/s).
		Keeps each box's current angle when the same number of boxes is re-set, so speed changes don't jump."""
		m = len(speeds)
		speeds = np.asarray(speeds, dtype=np.float32)
		prev = getattr(self, 'obs_count', 0)
		phases = self.obstacle_angles() - speeds * self.time if prev == m and m else np.zeros(m, dtype=np.float32)
		self.obs_count = m
		self._obs_host = {
			'center': np.asarray(centers, dtype=np.float32).reshape(m, 3),
			'half': np.asarray(half_extents, dtype=np.float32).reshape(m, 3),
			'axis': np.asarray(axes, dtype=np.float32).reshape(m, 3),
			'speed': speeds,
			'phase': np.asarray(phases, dtype=np.float32),
		}
		pad = lambda a: a if m else np.zeros((1,) + a.shape[1:], dtype=np.float32)  # kernels need a non-empty array even when obs_count is 0
		dev = self.device
		h = self._obs_host
		self.obs_center = wp.array(pad(h['center']), dtype=wp.vec3, device=dev)
		self.obs_half = wp.array(pad(h['half']), dtype=wp.vec3, device=dev)
		self.obs_axis = wp.array(pad(h['axis']), dtype=wp.vec3, device=dev)
		self.obs_speed = wp.array(pad(h['speed']), dtype=float, device=dev)
		self.obs_phase = wp.array(pad(h['phase']), dtype=float, device=dev)

	def obstacle_angles(self):
		"""Current angle (radians) of each obstacle, matching what the kernel uses."""
		h = self._obs_host
		return (h['phase'] + h['speed'] * self.time).astype(np.float32)

	def obstacles(self):
		"""(centers, half_extents, axes, angles) as numpy, for rendering."""
		h = self._obs_host
		return h['center'], h['half'], h['axis'], self.obstacle_angles()

	def reset(self, positions, radii, velocities=None, hues=None):
		"""Replaces every ball. positions (N, 3), radii (N,)."""
		n = len(radii)
		self.count = n
		radii = np.asarray(radii, dtype=np.float32)
		velocities = np.zeros((n, 3), dtype=np.float32) if velocities is None else velocities
		hues = np.random.random(n).astype(np.float32) if hues is None else hues
		dev = self.device
		self.x = wp.array(np.asarray(positions, dtype=np.float32).reshape(n, 3), dtype=wp.vec3, device=dev)
		self.v = wp.array(np.asarray(velocities, dtype=np.float32).reshape(n, 3), dtype=wp.vec3, device=dev)
		self.f = wp.zeros(n, dtype=wp.vec3, device=dev)
		self.radius = wp.array(radii, dtype=float, device=dev)
		self.mass = wp.array((radii / REF_RADIUS) ** 3, dtype=float, device=dev)
		self.hue = wp.array(np.asarray(hues, dtype=np.float32), dtype=float, device=dev)
		self.out = wp.zeros((len(OUT_CHANNELS), max(n, 1)), dtype=float, device=dev)
		self.max_radius = float(radii.max()) if n else 1.0

	def release(self):
		"""Frees device memory now, on the calling thread, instead of whenever the garbage collector gets to it."""
		wp.synchronize_device(self.device)
		self.x = self.v = self.f = self.radius = self.mass = self.hue = self.out = None
		self.obs_center = self.obs_half = self.obs_axis = self.obs_speed = self.obs_phase = None
		self.obs_count = 0
		self.grid = None
		self.count = 0

	def add(self, positions, radii):
		"""Appends balls, keeping the existing ones' state (round-trips through the host; fine for occasional spawns)."""
		if self.count == 0:
			self.reset(positions, radii)
			return
		new_n = len(radii)
		self.reset(
			np.concatenate([self.x.numpy(), np.asarray(positions, dtype=np.float32).reshape(new_n, 3)]),
			np.concatenate([self.radius.numpy(), np.asarray(radii, dtype=np.float32)]),
			velocities=np.concatenate([self.v.numpy(), np.zeros((new_n, 3), dtype=np.float32)]),
			hues=np.concatenate([self.hue.numpy(), np.random.random(new_n).astype(np.float32)]),
		)

	def splash(self, center, radius, strength):
		"""Kicks balls within radius of center outward, strength px/s at the center falling to 0 at radius."""
		if self.count == 0 or radius <= 0.0:
			return
		wp.launch(splash, dim=self.count, device=self.device, inputs=[self.x, self.v, wp.vec3(*center), radius, strength])

	def step(self, dt, substeps, gravity, damping, k, e_ball, mu_ball, e_wall, mu_wall,
			turb_strength=0.0, turb_scale=300.0, turb_speed=0.3):
		"""Advances dt seconds. damping is the fraction of velocity kept per second (1 = none).
		Turbulence: curl-noise acceleration (px/s^2) with eddies ~turb_scale px."""
		if dt <= 0.0:
			return
		if self.count == 0:
			self.time += dt  # keep obstacles turning with no balls
			return
		substeps = max(1, int(substeps))
		sub_dt = dt / substeps
		sub_damping = damping ** sub_dt
		g = wp.vec3(*gravity)
		turb_freq = 1.0 / max(turb_scale, 1.0)
		for _ in range(substeps):
			self.grid.build(points=self.x, radius=self.max_radius * 2.0)
			wp.launch(compute_forces, dim=self.count, device=self.device, inputs=[
				self.grid.id, self.x, self.v, self.radius, self.mass, self.f, self.max_radius,
				k, e_ball, mu_ball, e_wall, mu_wall, self.half_x, self.half_z, self.floor_y,
				self.obs_count, self.obs_center, self.obs_half, self.obs_axis, self.obs_speed, self.obs_phase, self.time,
				turb_strength, turb_freq, self.time * turb_speed,
			])
			wp.launch(integrate, dim=self.count, device=self.device, inputs=[
				self.x, self.v, self.f, self.mass, g, sub_damping, sub_dt, MAX_SPEED,
			])
			self.time += sub_dt

	def output(self, scale, color_mode, sat, val, speed_max, r_min, r_max, hue_cold):
		"""Returns float32 (len(OUT_CHANNELS), count): one row per channel, ready for Script CHOP copyNumpyArray."""
		if self.count == 0:
			return np.zeros((len(OUT_CHANNELS), 0), dtype=np.float32)
		wp.launch(write_output, dim=self.count, device=self.device, inputs=[
			self.x, self.v, self.radius, self.hue, self.out, scale, color_mode, sat, val, speed_max, r_min, r_max, hue_cold,
		])
		return self.out.numpy()
