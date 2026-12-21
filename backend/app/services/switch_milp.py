import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp


def optimize_switch_milp(
    deficit_kg: int,
    moq_kg: int,
    air_freight_usd: float,
    mill_premium_usd: float,
    ud_fee_usd: float,
    ud_days: int,
    days_to_cutoff: int,
    secondary_po_demand_kg: int = 350,
    mill_lead_days: int = 2,
) -> dict:
    """
    SciPy MILP Switch & MOQ Reallocation Optimizer:
    Decision variables:
      x[0] in {0, 1}: switch to buyer-approved Mill C
      x[1] >= 0: kg of Mill C MOQ buffer reallocated to secondary PO (#412)
    Objective: minimize total disruption cost (air freight if x[0]=0, else mill premium + UD fee - deadstock recovery).
    """
    feasible_cutoff = (ud_days + mill_lead_days) <= days_to_cutoff
    if not feasible_cutoff:
        return {
            "solver": "scipy.optimize.milp",
            "recommend_switch": False,
            "allocated_buffer_kg": 0,
            "optimal_cost_usd": round(air_freight_usd, 2),
            "baseline_air_cost_usd": round(air_freight_usd, 2),
        }

    buffer_avail = max(0, moq_kg - deficit_kg)
    # Cost of x[0]=1 is (mill_premium + ud_fee) - air_freight (delta vs staying on air)
    # Value of reallocating 1 kg of buffer saves ~$3.20 deadstock holding cost
    c = np.array([(mill_premium_usd + ud_fee_usd) - air_freight_usd, -3.20], dtype=float)
    integrality = np.array([1, 0])
    bounds = Bounds(lb=[0.0, 0.0], ub=[1.0, float(min(buffer_avail, secondary_po_demand_kg))])

    # Constraint: x[1] <= buffer_avail * x[0]  =>  -buffer_avail * x[0] + x[1] <= 0
    constraints = LinearConstraint(np.array([[-float(buffer_avail), 1.0]]), -np.inf, 0.0)
    res = milp(c=c, integrality=integrality, bounds=bounds, constraints=constraints)

    if res.success and res.x is not None:
        do_switch = bool(round(res.x[0]) == 1)
        alloc_kg = int(round(res.x[1])) if do_switch else 0
        opt_cost = max(0.0, (mill_premium_usd + ud_fee_usd) - 3.20 * alloc_kg) if do_switch else air_freight_usd
        return {
            "solver": "scipy.optimize.milp",
            "recommend_switch": do_switch,
            "allocated_buffer_kg": alloc_kg,
            "optimal_cost_usd": round(opt_cost, 2),
            "baseline_air_cost_usd": round(air_freight_usd, 2),
        }

    return {
        "solver": "scipy.optimize.milp",
        "recommend_switch": (mill_premium_usd + ud_fee_usd) < air_freight_usd,
        "allocated_buffer_kg": min(buffer_avail, secondary_po_demand_kg),
        "optimal_cost_usd": round(min(air_freight_usd, mill_premium_usd + ud_fee_usd), 2),
        "baseline_air_cost_usd": round(air_freight_usd, 2),
    }
