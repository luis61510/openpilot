from openpilot.common.constants import CV

# In-lane obstacle avoidance: conservative city/arterial operating window.
OBS_MIN_V_KPH = 20.0
OBS_MAX_V_KPH = 80.0
OBS_MIN_DIST_M = 8.0
OBS_MAX_DIST_M = 55.0
OBS_MIN_Y_M = 0.75
OBS_MAX_Y_M = 2.05
OBS_MAX_VREL_MS = -1.0
OBS_SLOW_VLEAD_MS = 4.0
OBS_HALF_CAR_W_M = 0.96
OBS_LANE_MARGIN_M = 0.30
OBS_MIN_OFFSET_M = 0.12
OBS_MAX_OFFSET_M = 0.35
OBS_MAX_CURV_BIAS = 0.00120
OBS_AVOID_RAMP_RATE = 0.00100
OBS_LEAD_MIN_PROB = 0.40
OBS_LANE_MIN_PROB = 0.35
OBS_EDGE_MAX_STD = 1.0
OBS_EDGE_LOOKAHEAD_MIN_M = 15.0
OBS_EDGE_LOOKAHEAD_MAX_M = 45.0
OBS_EDGE_PINCH_MIN_M = 0.35
OBS_EDGE_INTRUDE_MAX_Y_M = 2.25

# Match the existing steering-assist guardrails.
OBS_MAX_BASE_CURV = 0.004


class TeslaVisualRadarSideAvoidance:
  """Rate-limited in-lane offset around a slow/encroaching side obstacle.

  Fuses radarState.leadOne and modelV2.leadsV3 with modelV2 laneLines/roadEdges.
  It deliberately excludes the OPC4 highway blindspot nudge and all P4-only
  ultrasonic/narrow-road logic. A Tesla blindspot warning on either side vetoes
  this controller so it cannot stack with the separate blindspot steering assist.
  """

  def __init__(self):
    self._bias = 0.0

  def reset(self):
    self._bias = 0.0

  @staticmethod
  def _extract_forward_lead(car_state, model_v2, radar_state):
    """Return closest qualifying (distance, y_right, relative_speed)."""
    candidates = []

    if radar_state is not None:
      lead = getattr(radar_state, "leadOne", None)
      if lead is not None and getattr(lead, "status", getattr(lead, "present", False)):
        # Radar yRel is positive LEFT; model/device convention here is +RIGHT.
        candidates.append((float(lead.dRel), float(-lead.yRel), float(lead.vRel)))

    if model_v2 is not None:
      leads = getattr(model_v2, "leadsV3", None)
      if leads:
        for item in leads:
          if (getattr(item, "prob", 0.0) >= OBS_LEAD_MIN_PROB
              and len(getattr(item, "x", [])) > 0
              and len(getattr(item, "y", [])) > 0
              and len(getattr(item, "v", [])) > 0):
            candidates.append((float(item.x[0]), float(item.y[0]), float(item.v[0]) - float(car_state.vEgo)))

    best = None
    for distance, y_right, v_rel in candidates:
      if not (OBS_MIN_DIST_M <= distance <= OBS_MAX_DIST_M):
        continue
      if not (OBS_MIN_Y_M <= abs(y_right) <= OBS_MAX_Y_M):
        continue
      v_lead = float(car_state.vEgo) + v_rel
      if v_rel > OBS_MAX_VREL_MS and v_lead >= OBS_SLOW_VLEAD_MS:
        continue
      if best is None or distance < best[0]:
        best = (distance, y_right, v_rel)
    return best

  @staticmethod
  def _min_boundary_dist(boundary, escape_left: bool, max_x_m: float) -> float | None:
    ys = getattr(boundary, "y", None)
    if ys is None or len(ys) == 0:
      return None

    xs = getattr(boundary, "x", None)
    distances = []
    if xs is not None and len(xs) == len(ys) and max_x_m > 0.0:
      limit_x = max_x_m + 3.0
      for i, (x_value, y_value) in enumerate(zip(xs, ys)):
        if i == 0 or 0.0 <= float(x_value) <= limit_x:
          distances.append(-float(y_value) if escape_left else float(y_value))
        elif float(x_value) > limit_x:
          distances.append(-float(y_value) if escape_left else float(y_value))
          break
    else:
      distances.append(-float(ys[0]) if escape_left else float(ys[0]))

    if not distances:
      return None
    minimum = min(distances)
    return minimum if minimum > 0.0 else 0.0

  @classmethod
  def _escape_side_clearance_m(cls, model_v2, escape_left: bool, max_x_m: float = 0.0) -> float:
    bounds = []
    lane_lines = getattr(model_v2, "laneLines", None)
    lane_probs = getattr(model_v2, "laneLineProbs", None)
    if lane_lines and len(lane_lines) >= 4:
      index = 1 if escape_left else 2
      probability = float(lane_probs[index]) if lane_probs and len(lane_probs) > index else 0.0
      if probability >= OBS_LANE_MIN_PROB:
        distance = cls._min_boundary_dist(lane_lines[index], escape_left, max_x_m)
        if distance is not None:
          bounds.append(distance)

    road_edges = getattr(model_v2, "roadEdges", None)
    if road_edges and len(road_edges) >= 2:
      index = 0 if escape_left else 1
      distance = cls._min_boundary_dist(road_edges[index], escape_left, max_x_m)
      if distance is not None:
        bounds.append(distance)

    if not bounds:
      return 0.0
    return min(bounds) - OBS_HALF_CAR_W_M - OBS_LANE_MARGIN_M

  @staticmethod
  def _road_edge_pinch(edge, is_left: bool) -> tuple[bool, float]:
    xs = getattr(edge, "x", None)
    ys = getattr(edge, "y", None)
    if xs is None or ys is None or len(xs) == 0 or len(xs) != len(ys):
      return False, 0.0

    near_distances = []
    ahead_min = None
    ahead_x = 0.0
    for x_value, y_value in zip(xs, ys):
      x = float(x_value)
      distance = -float(y_value) if is_left else float(y_value)
      if distance <= 0.0:
        continue
      if 0.0 <= x <= 6.0:
        near_distances.append(distance)
      elif OBS_EDGE_LOOKAHEAD_MIN_M <= x <= OBS_EDGE_LOOKAHEAD_MAX_M:
        if ahead_min is None or distance < ahead_min:
          ahead_min = distance
          ahead_x = x

    if not near_distances or ahead_min is None:
      return False, 0.0
    pinch = min(near_distances) - ahead_min
    return pinch >= OBS_EDGE_PINCH_MIN_M and ahead_min <= OBS_EDGE_INTRUDE_MAX_Y_M, ahead_x

  def _compute_road_edge_intrusion_bias(self, car_state, model_v2, speed_kph: float) -> float:
    if not (OBS_MIN_V_KPH <= speed_kph <= OBS_MAX_V_KPH):
      return 0.0

    edges = getattr(model_v2, "roadEdges", None)
    if edges is None or len(edges) < 2:
      return 0.0

    stds = getattr(model_v2, "roadEdgeStds", None)
    left_ok = stds is None or len(stds) < 2 or float(stds[0]) <= OBS_EDGE_MAX_STD
    right_ok = stds is None or len(stds) < 2 or float(stds[1]) <= OBS_EDGE_MAX_STD
    left_pinch, left_x = self._road_edge_pinch(edges[0], is_left=True) if left_ok else (False, 0.0)
    right_pinch, right_x = self._road_edge_pinch(edges[1], is_left=False) if right_ok else (False, 0.0)

    # If both sides pinch (or neither does), do not guess an escape direction.
    if left_pinch == right_pinch:
      return 0.0

    escape_left = right_pinch
    # A blindspot warning only vetoes movement INTO that occupied side.
    if (escape_left and bool(getattr(car_state, "leftBlindspot", False))) or (
      not escape_left and bool(getattr(car_state, "rightBlindspot", False))
    ):
      return 0.0
    pinch_x = right_x if right_pinch else left_x
    clearance = self._escape_side_clearance_m(model_v2, escape_left, max_x_m=pinch_x)
    if clearance < OBS_MIN_OFFSET_M:
      return 0.0

    offset = min(clearance, OBS_MAX_OFFSET_M)
    lookahead = max(16.0, float(car_state.vEgo) * 1.5)
    curvature = min(2.0 * offset / (lookahead * lookahead), OBS_MAX_CURV_BIAS)
    return curvature if escape_left else -curvature

  def _compute_forward_obstacle_bias(self, car_state, model_v2, radar_state, speed_kph: float) -> float:
    if not (OBS_MIN_V_KPH <= speed_kph <= OBS_MAX_V_KPH):
      return 0.0

    lead = self._extract_forward_lead(car_state, model_v2, radar_state)
    if lead is None:
      return self._compute_road_edge_intrusion_bias(car_state, model_v2, speed_kph)

    distance, y_right, _v_rel = lead
    # +y is RIGHT: obstacle on right -> escape LEFT (+curvature).
    escape_left = y_right > 0.0
    # Link obstacle avoidance to Tesla BSM: never move toward an occupied escape side.
    if (escape_left and bool(getattr(car_state, "leftBlindspot", False))) or (
      not escape_left and bool(getattr(car_state, "rightBlindspot", False))
    ):
      return 0.0
    clearance = self._escape_side_clearance_m(model_v2, escape_left, max_x_m=distance)
    if clearance < OBS_MIN_OFFSET_M:
      return 0.0

    offset = min(clearance, OBS_MAX_OFFSET_M)
    lookahead = max(16.0, float(car_state.vEgo) * 1.5)
    curvature = min(2.0 * offset / (lookahead * lookahead), OBS_MAX_CURV_BIAS)
    return curvature if escape_left else -curvature

  def update(
    self,
    car_state,
    model_v2,
    radar_state,
    lat_active: bool,
    lane_change_active: bool,
    base_curvature: float,
    enabled: bool,
    dt: float = 0.01,
  ) -> float:
    if not enabled or not lat_active or model_v2 is None:
      self.reset()
      return base_curvature

    # If a new BSM alert appears on the side the current bias is steering toward,
    # clear that bias immediately rather than slowly ramping through an unsafe direction.
    if ((bool(car_state.leftBlindspot) and self._bias > 0.0)
        or (bool(car_state.rightBlindspot) and self._bias < 0.0)):
      self.reset()
      return base_curvature

    speed_kph = float(car_state.vEgo) * CV.MS_TO_KPH
    safe_to_consider = (
      OBS_MIN_V_KPH <= speed_kph <= OBS_MAX_V_KPH
      and not lane_change_active
      and not bool(car_state.leftBlinker)
      and not bool(car_state.rightBlinker)
      and not bool(car_state.steeringPressed)
      and abs(base_curvature) < OBS_MAX_BASE_CURV
    )

    target_bias = self._compute_forward_obstacle_bias(car_state, model_v2, radar_state, speed_kph) if safe_to_consider else 0.0

    max_step = OBS_AVOID_RAMP_RATE * max(float(dt), 0.0)
    if target_bias > self._bias:
      self._bias = min(target_bias, self._bias + max_step)
    elif target_bias < self._bias:
      self._bias = max(target_bias, self._bias - max_step)

    return base_curvature + self._bias
