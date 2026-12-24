"""Usage: python Study/Project/claude_checks/fixed_design_6opt.py [USD_2023] [option ...]
Fixed-design 6-option comparison on the user's Study flowsheet (gravity, 1 MGD, EBCT 600 s, h 8 ft, j=1, USD_2023)."""
import sys, importlib.util, pyomo.environ as pyo
from idaes.core.util.model_statistics import degrees_of_freedom
from pyomo.util.check_units import assert_units_consistent

import types, re, pathlib
CUR = sys.argv[1] if len(sys.argv) > 1 else "USD_2023"
ONLY = sys.argv[2:]  # optional subset of options
FS = pathlib.Path(__file__).resolve().parent.parent / "gac_optimization.py"
src = FS.read_text(encoding="utf8")
src, n = re.subn(r"m\.fs\.costing\.base_currency = pyo\.units\.USD_\d{4}", f"m.fs.costing.base_currency = pyo.units.{CUR}", src)
assert n == 1, "base_currency line not found in gac_optimization.py"
g = types.ModuleType("gopt"); g.__file__ = str(FS)
exec(compile(src, g.__file__, "exec"), g.__dict__)

if __name__ == "__main__":
    opts = ["watertap", "onsite", "offsite_nonhaz", "offsite_haz", "disposal_nonhaz", "disposal_haz"]
    regen_frac = {"watertap": 0.7, "onsite": 0.9, "offsite_nonhaz": 0.7, "offsite_haz": 0.7,
                  "disposal_nonhaz": 0, "disposal_haz": 0}
    Orig = g.UnitModelCostingBlock
    rows = []
    for opt in (ONLY or opts):
        def Patched(*a, _o=opt, **k):
            k["costing_method_arguments"] = dict(k["costing_method_arguments"], regen_option=_o)
            return Orig(*a, **k)
        g.UnitModelCostingBlock = Patched
        m = g.build(material_flow_basis="molar", film_transfer_coefficient_type="calculated",
                    surface_diffusion_coefficient_type="calculated", diffusivity_calculation="HaydukLaudie",
                    cost_contactor_type="gravity", solute="solute", cphsdm_method="input")
        m.fs.gac.bed_length.fix(8 * 0.3048)
        m.fs.gac.ebct.fix(600)
        p = m.fs.costing.gac_gravity
        p.regen_frac.fix(regen_frac[opt]); p.num_contactors_op.fix(1); p.num_contactors_redundant.fix(1)
        p.onsite_labor_cost.fix(45.51)
        assert_units_consistent(m)
        dof = degrees_of_freedom(m)
        try:
            res = g.initialize(m)
        except Exception as e:
            print('FAILED', opt, str(e)[-60:]); continue
        c = m.fs.gac.costing; fc = m.fs.costing
        v = lambda n: pyo.value(getattr(c, n)) if hasattr(c, n) else float("nan")
        rows.append(dict(opt=opt, dof=dof, term=str(res.solver.termination_condition),
            LCOW=pyo.value(fc.LCOW), capex=v("capital_cost"), opex_unit=v("fixed_operating_cost"),
            mlc=pyo.value(fc.maintenance_labor_chemical_operating_cost),
            contactor=v("contactor_cost"), adsorbent=v("adsorbent_cost"), other=v("other_process_cost"),
            tank=v("tank_cost"), furnace=v("furnace_cost"), regen=v("gac_regen_cost"), makeup=v("gac_makeup_cost"),
            transport=v("transport_cost"), disposal=v("disposal_cost"), mlc_off=v("mlc_furnace_offset"),
            elec=pyo.value(fc.aggregate_flow_costs["electricity"]) if "electricity" in fc.aggregate_flow_costs else 0))
        if opt == "watertap":
            gac = m.fs.gac
            print("design: Q m3/s", pyo.value(m.fs.feed.properties[0].flow_vol_phase["Liq"]),
                  "| bed_vol m3", round(pyo.value(gac.bed_volume),2), "| bed_mass ton", round(pyo.value(pyo.units.convert(gac.bed_mass_gac, to_units=pyo.units.ton)),2),
                  "| op_time d", round(pyo.value(pyo.units.convert(gac.operational_time, to_units=pyo.units.day)),1),
                  "| usage kg/yr", round(pyo.value(pyo.units.convert(gac.gac_usage_rate, to_units=pyo.units.kg/pyo.units.year))),
                  "| bed_area m2", round(pyo.value(gac.bed_area),2), "| currency", fc.base_currency)
    keys = ["dof","term","LCOW","capex","opex_unit","mlc","elec","contactor","adsorbent","other","tank","furnace","regen","makeup","transport","disposal","mlc_off"]
    print(f"{'':16s}" + "".join(f"{r['opt']:>16s}" for r in rows))
    for k in keys:
        print(f"{k:16s}" + "".join((f"{r[k]:>16.4f}" if k=="LCOW" else f"{r[k]:>16,.0f}") if isinstance(r[k], float) else f"{str(r[k]):>16s}" for r in rows))
