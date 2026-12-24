"""Usage: python Study/Project/claude_checks/check_opt.py <regen_option>
Reference pressure flowsheet (watertap/flowsheets/gac/gac.py) with a given regen_option; prints cost breakdown."""
import sys, pyomo.environ as pyo
import watertap.flowsheets.gac.gac as g
from pyomo.util.check_units import assert_units_consistent
from idaes.core.util.model_statistics import degrees_of_freedom
if __name__ == "__main__":
    opt = sys.argv[1]
    Orig = g.UnitModelCostingBlock
    def Patched(*a, **k):
        k["costing_method_arguments"] = dict(k["costing_method_arguments"], regen_option=opt)
        return Orig(*a, **k)
    g.UnitModelCostingBlock = Patched
    m = g.build(material_flow_basis="molar", film_transfer_coefficient_type="calculated",
                surface_diffusion_coefficient_type="calculated", diffusivity_calculation="HaydukLaudie",
                cost_contactor_type="pressure")
    frac = {"onsite": 0.9, "offsite_nonhaz": 0.7, "offsite_haz": 0.7, "disposal_nonhaz": 0.0, "disposal_haz": 0.0}
    if opt in frac:
        m.fs.costing.gac_pressure.regen_frac.fix(frac[opt])
    assert_units_consistent(m)
    print(opt, "| units OK | DOF", degrees_of_freedom(m))
    if degrees_of_freedom(m) != 0:
        sys.exit()
    g.initialize(m); res = g.optimize(m)
    c = m.fs.gac.costing
    print("solve", res.solver.termination_condition, "| LCOW", pyo.value(m.fs.costing.LCOW))
    for n in ["mlc_furnace_offset","regen_capacity","n_trucks","shipments","capital_cost","contactor_cost","adsorbent_cost","other_process_cost","tank_cost","furnace_cost",
              "fixed_operating_cost","gac_regen_cost","gac_makeup_cost",
              "regen_mass_annual","regen_mass_ref","regen_unit_cost_epa","makeup_unit_cost_epa","transport_cost","disposal_cost","gac_mass_annual","makeup_mass_annual","tank_volume"]:
        if hasattr(c, n):
            v = getattr(c, n); print(f"  {n:22s} {pyo.value(v):14.6g}  {pyo.units.get_units(v)}")
    print("  op_time_yr", pyo.value(pyo.units.convert(m.fs.gac.operational_time, to_units=pyo.units.year)), "bed_ton", pyo.value(pyo.units.convert(m.fs.gac.bed_mass_gac, to_units=pyo.units.ton)))
