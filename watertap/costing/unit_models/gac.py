#################################################################################
# WaterTAP Copyright (c) 2020-2026, The Regents of the University of California,
# through Lawrence Berkeley National Laboratory, Oak Ridge National Laboratory,
# National Laboratory of the Rockies, and National Energy Technology
# Laboratory (subject to receipt of any required approvals from the U.S. Dept.
# of Energy). All rights reserved.
#
# Please see the files COPYRIGHT.md and LICENSE.md for full copyright and license
# information, respectively. These files are also available online at the URL
# "https://github.com/watertap-org/watertap/"
#################################################################################

import pyomo.environ as pyo
from idaes.core.util.exceptions import ConfigurationError
from idaes.core.util.misc import StrEnum
from idaes.core.util.math import smooth_min
from idaes.core.util.math import smooth_max
from scipy._lib.pyprima.cobyla import initialize

from watertap.custom_exceptions import FrozenPipes

from ..util import (
    register_costing_parameter_block,
    make_capital_cost_var,
    make_fixed_operating_cost_var,
)


class ContactorType(StrEnum):
    pressure = "pressure"
    gravity = "gravity"


def cost_gac(blk, contactor_type=ContactorType.pressure, regen_option="watertap"):
    """
    3 equation capital cost estimation for GAC systems with: (i), contactor/pressure vessel cost by polynomial as a
    function of individual contactor volume; (ii), initial charge of GAC adsorbent cost by exponential as a function of
    required mass of GAC adsorbent; and (iii), other process costs (vessels, pipes, instrumentation, and controls)
    calculated by power law as a function of total contactor(s) volume. Operating costs calculated as the required
    makeup and regeneration of GAC adsorbent. Energy consumption is estimated from that required for booster, backwash,
    and residual pumps as a function of total contactor(s) volume.

    Args:
        contactor_type: ContactorType Enum indicating whether to cost based on steel pressure vessels or concrete,
            default = ContactorType.pressure
    """

    # costing data parameters based on contactor type
    if contactor_type == ContactorType.pressure:
        cost_gac_pressure(blk, regen_option)
    elif contactor_type == ContactorType.gravity:
        cost_gac_gravity(blk, regen_option)
    else:
        raise ConfigurationError(
            f"{blk.unit_model.name} received invalid argument for contactor_type:"
            f" {contactor_type}. Argument must be a member of the ContactorType Enum."
        )


def build_gac_cost_param_block_pressure(blk):
    _build_gac_cost_param_block(blk, ContactorType.pressure)


def build_gac_cost_param_block_gravity(blk):
    _build_gac_cost_param_block(blk, ContactorType.gravity)


@register_costing_parameter_block(
    build_rule=build_gac_cost_param_block_pressure,
    parameter_block_name="gac_pressure",
)
def cost_gac_pressure(blk, regen_option="watertap"):
    """
    3 equation capital cost estimation for GAC systems with: (i), contactor/pressure vessel cost by polynomial as a
    function of individual contactor volume; (ii), initial charge of GAC adsorbent cost by exponential as a function of
    required mass of GAC adsorbent; and (iii), other process costs (vessels, pipes, instrumentation, and controls)
    calculated by power law as a function of total contactor(s) volume. Operating costs calculated as the required
    makeup and regeneration of GAC adsorbent. Energy consumption is estimated from that required for booster, backwash,
    and residual pumps as a function of total contactor(s) volume.

    This function costs assuming steel pressure-fed vessels.
    """
    parameter_blk = blk.costing_package.gac_pressure
    _cost_gac(blk, parameter_blk, ContactorType.pressure, regen_option)


@register_costing_parameter_block(
    build_rule=build_gac_cost_param_block_gravity,
    parameter_block_name="gac_gravity",
)
def cost_gac_gravity(blk, regen_option="watertap"):
    """
    3 equation capital cost estimation for GAC systems with: (i), contactor/pressure vessel cost by polynomial as a
    function of individual contactor volume; (ii), initial charge of GAC adsorbent cost by exponential as a function of
    required mass of GAC adsorbent; and (iii), other process costs (vessels, pipes, instrumentation, and controls)
    calculated by power law as a function of total contactor(s) volume. Operating costs calculated as the required
    makeup and regeneration of GAC adsorbent. Energy consumption is estimated from that required for booster, backwash,
    and residual pumps as a function of total contactor(s) volume.

    This function costs assuming concrete gravity-fed basins.
    """
    parameter_blk = blk.costing_package.gac_gravity
    _cost_gac(blk, parameter_blk, ContactorType.gravity, regen_option)


def _build_gac_cost_param_block(blk, contactor_type):
    adsorbent_unit_cost_coeff_data = {0: 4.58342, 1: -1.25311e-5}
    if contactor_type == ContactorType.pressure:
        contactor_cost_coeff_data = {0: 10010.9, 1: 2204.95, 2: -15.9378, 3: 0.110592}
        other_cost_param_data = {0: 16660.7, 1: 0.552207}
        energy_consumption_coeff_data = {0: 8.09926e-4, 1: 8.70577e-4, 2: 0}
    elif contactor_type == ContactorType.gravity:
        contactor_cost_coeff_data = {0: 75131.3, 1: 735.550, 2: -1.01827, 3: 0.000000}
        other_cost_param_data = {0: 38846.9, 1: 0.490571}
        energy_consumption_coeff_data = {0: 0.123782, 1: 0.132403, 2: -1.41512e-5}
    else:
        raise FrozenPipes(
            f"{blk.unit_model.name} GAC costing unable to proceed. "
            "Invalid contactor type provided."
        )

    # ---------------------------------------------------------------------
    # design options

    blk.num_contactors_op = pyo.Var(
        initialize=1,
        units=pyo.units.dimensionless,
        doc="number of GAC contactors in operation in parallel",
    )
    blk.num_contactors_redundant = pyo.Var(
        initialize=1,
        units=pyo.units.dimensionless,
        doc="number of off-line redundant GAC contactors in parallel",
    )
    blk.regen_frac = pyo.Var(
        initialize=0.70,  ## on-site 0.9, off-site 0.7, disposal x
        units=pyo.units.dimensionless,
        doc="fraction of spent GAC adsorbent that can be regenerated for reuse",
    )

    # ---------------------------------------------------------------------
    # correlation reference points

    blk.bed_mass_max_ref = pyo.Var(
        initialize=18143.7,
        units=pyo.units.kg,
        doc="reference maximum value of GAC mass needed for initial charge where "
        "economy of scale no longer discounts the unit price",
    )

    # ---------------------------------------------------------------------
    # correlation parameter data

    # USD_2020 embedded in equation
    blk.contactor_cost_coeff = pyo.Var(
        contactor_cost_coeff_data,
        initialize=contactor_cost_coeff_data,
        units=pyo.units.dimensionless,
        doc="contactor polynomial cost coefficients",
    )
    # USD_2020 * kg**-1 embedded in equation adsorbent_unit_cost_constraint
    blk.adsorbent_unit_cost_coeff = pyo.Var(
        adsorbent_unit_cost_coeff_data,
        initialize=adsorbent_unit_cost_coeff_data,
        units=pyo.units.dimensionless,
        doc="GAC adsorbent cost exponential function parameters",
    )
    # USD_2020 embedded in equation other_process_cost_constraint
    blk.other_cost_param = pyo.Var(
        other_cost_param_data,
        initialize=other_cost_param_data,
        units=pyo.units.dimensionless,
        doc="other process cost power law parameters",
    )
    blk.regen_unit_cost = pyo.Var(
        initialize=4.28352,
        units=pyo.units.USD_2020 * pyo.units.kg**-1,
        doc="unit cost to regenerate spent GAC adsorbent by an offsite regeneration facility",
    )
    blk.makeup_unit_cost = pyo.Var(
        initialize=4.58223,
        units=pyo.units.USD_2020 * pyo.units.kg**-1,
        doc="unit cost to makeup spent GAC adsorbent with fresh adsorbent",
    )
    # kW embedded in equation energy_consumption_constraint
    blk.energy_consumption_coeff = pyo.Var(
        energy_consumption_coeff_data,
        initialize=energy_consumption_coeff_data,
        units=pyo.units.dimensionless,
        doc="energy consumption polynomial coefficients",
    )

    ## parameters for each regen options
    blk.makeup_unit_cost_epa_coeff = pyo.Var(
        initialize=4.6333,
        units=pyo.units.USD_2021 / pyo.units.kg,
        doc=""
    )
    blk.makeup_unit_cost_epa_exp = pyo.Var(
        initialize=-1.2427e-5,
        units=pyo.units.kg**-1,
        doc=""
    )
    blk.regen_unit_cost_epa_coeff = pyo.Var(
        initialize=4.3914,
        units=pyo.units.USD_2021 / pyo.units.kg,
        doc=""
    )
    blk.regen_unit_cost_epa_exp = pyo.Var(
        initialize=-2.9154e-5,
        units=pyo.units.kg**-1,
        doc=""
    )
    blk.tank_cost_coeff = pyo.Var(
        initialize=308.94,
        units=pyo.units.USD_2021,  ## 확인 필요
        doc=""
    )
    blk.tank_cost_exp = pyo.Var(
        initialize=0.5015,
        units=pyo.units.dimensionless,
        doc=""
    )
    ## blk.tank_volume_factor <얘는 그냥 _cost_gac 안에 상수로 (1.33)
    ## blk.furnace_capacity_factor <얘도 (1/0.85)
    blk.furnace_cost_coeff = pyo.Var(
        initialize=97378.2,
        units=pyo.units.USD_2021,
        doc=""
    )
    blk.furnace_cost_exp = pyo.Var(
        initialize=0.3834,
        units=pyo.units.dimensionless,
        doc=""
    )
    blk.onsite_material_cost_coeff = pyo.Var(
        initialize=8451.4,
        units=pyo.units.USD_2021 / pyo.units.year,
        doc=""
    )
    blk.onsite_material_cost_exp = pyo.Var(
        initialize=0.2017,
        units=pyo.units.dimensionless,
        doc=""
    )
    blk.onsite_labor_hours_coeff = pyo.Var(
        initialize=2.2515,
        units=pyo.units.hr / pyo.units.year,
        doc=""
    )
    blk.onsite_labor_hours_exp = pyo.Var(
        initialize=0.7554,
        units=pyo.units.dimensionless,
        doc=""
    )
    ## labor cost ; fs에서 구간별로 바꾸기
    blk.onsite_labor_cost = pyo.Var(
        initialize=45.51,
        units=pyo.units.USD_2021 / pyo.units.hr,
        doc=""
    )
    blk.onsite_elec_use_coeff = pyo.Var(
        initialize=9.1217,
        units=pyo.units.kWh / pyo.units.year,
        doc=""
    )
    blk.onsite_elec_use_exp = pyo.Var(
        initialize=1.0475,
        units=pyo.units.dimensionless,
        doc=""
    )
    blk.onsite_elec_unit_cost = pyo.Var(
        initialize=0.11,
        units=pyo.units.USD_2021 / pyo.units.kWh,
        doc=""
    )
    blk.onsite_gas_use_coeff = pyo.Var(
        initialize=28.161,
        units=pyo.units.therm / pyo.units.yr,
        doc=""
    )
    blk.onsite_gas_unit_cost = pyo.Var(
        initialize=0.5786,
        units=pyo.units.USD_2021 / pyo.units.therm,
        doc=""
    )
    blk.transport_unit_cost_nonhaz = pyo.Var(
        initialize=0.212,
        units=pyo.units.USD_2021 / (pyo.units.ton*pyo.units.mile),
        doc=""
    )
    blk.transport_unit_cost_haz = pyo.Var(
        initialize=0.283,
        units=pyo.units.USD_2021 / (pyo.units.ton*pyo.units.mile),
        doc=""
    )
    blk.transport_distance_nonhaz = pyo.Var(
        initialize=10,
        units=pyo.units.mile,
        doc=""
    )
    blk.transport_distance_haz = pyo.Var(
        initialize=200,
        units=pyo.units.mile,
        doc=""
    )
    ## transport minimum charge; [$/shipments], shipments [#/year]
    blk.transport_min_charge = pyo.Var(
        initialize=3392,
        units=pyo.units.USD_2021,
        doc=""
    )
    blk.max_waste_ship = pyo.Var(
        initialize=18,
        units=pyo.units.ton,
        doc=""
    )
    blk.disposal_unit_cost_nonhaz = pyo.Var(
        initialize=110.04,
        units=pyo.units.USD_2021 / pyo.units.ton,
        doc=""
    )
    blk.disposal_unit_cost_haz = pyo.Var(
        initialize=363.41,
        units=pyo.units.USD_2021 / pyo.units.ton,
        doc=""
    )

    blk.basin_thickness = pyo.Var(
        initialize=1,
        units=pyo.units.ft,
        doc=""
    )
    blk.bed_expansion = pyo.Var(
        initialize=0.5,
        units=pyo.units.dimensionless,
        doc=""
    )
    blk.basin_freeboard = pyo.Var(
        initialize=2,
        units=pyo.units.ft,
        doc=""
    )
    blk.concrete_unit_cost = pyo.Var(
        initialize=739.61,
        units=pyo.units.USD_2021 / pyo.units.yd**3,
        doc=""
    )
    blk.internals_first_coeff = pyo.Var(
        initialize = {0: 47002.72, 1: 52.0904, 2: 0.013916018, 3: -5.629e-6},
        units=pyo.units.USD_2021,
        doc=""
    )
    blk.internals_add_coeff = pyo.Var(
        initialize =
    )


def _cost_gac(blk, parameter_blk, contactor_type, regen_option):
    """
    3 equation capital cost estimation for GAC systems with: (i), contactor/pressure vessel cost by polynomial as a
    function of individual contactor volume; (ii), initial charge of GAC adsorbent cost by exponential as a function of
    required mass of GAC adsorbent; and (iii), other process costs (vessels, pipes, instrumentation, and controls)
    calculated by power law as a function of total contactor(s) volume. Operating costs calculated as the required
    makeup and regeneration of GAC adsorbent. Energy consumption is estimated from that required for booster, backwash,
    and residual pumps as a function of total contactor(s) volume.

    Args:
        parameter_blk: the block containing the global-level parameters utilized to cost GAC
    """

    # ---------------------------------------------------------------------

    allowed = ["watertap", "onsite", "offsite_nonhaz", "offsite_haz", "disposal_nonhaz", "disposal_haz"]
    if regen_option not in allowed:
        raise ConfigurationError(f"{blk.unit_model.name} received invalid regen option. Regen option must be one of {allowed}.")

    use_epa_bed = contactor_type == ContactorType.gravity and regen_option != "watertap"

    make_capital_cost_var(blk)
    blk.contactor_cost = pyo.Var(
        initialize=1e5,
        domain=pyo.NonNegativeReals,
        units=blk.costing_package.base_currency,
        doc="Unit contactor(s) capital cost",
    )
    blk.bed_mass_gac_ref = pyo.Var(
        initialize=4,
        domain=pyo.NonNegativeReals,
        units=pyo.units.kg,
        doc="Reference value of GAC mass needed for initial charge where "
        "economy of scale no longer discounts the unit price",
    )
    blk.adsorbent_unit_cost = pyo.Var(
        initialize=2,
        domain=pyo.NonNegativeReals,
        units=blk.costing_package.base_currency * pyo.units.kg**-1,
        doc="GAC adsorbent cost per unit mass",
    )
    blk.adsorbent_cost = pyo.Var(
        initialize=1e5,
        domain=pyo.NonNegativeReals,
        units=blk.costing_package.base_currency,
        doc="Unit adsorbent capital cost",
    )
    blk.other_process_cost = pyo.Var(
        initialize=1e5,
        domain=pyo.NonNegativeReals,
        units=blk.costing_package.base_currency,
        doc="Unit other process capital cost",
    )
    blk.energy_consumption = pyo.Var(
        initialize=100,
        domain=pyo.NonNegativeReals,
        units=pyo.units.kW,
        doc="Approximate GAC system energy consumption",
    )

    ## intermediate variables to shorten constraint code
    num_contactors = (
        parameter_blk.num_contactors_op + parameter_blk.num_contactors_redundant
    )
    unit_contactor_volume = blk.unit_model.bed_volume / parameter_blk.num_contactors_op
    total_bed_volume = num_contactors * unit_contactor_volume

    blk.contactor_cost_constraint = pyo.Constraint(
        expr=blk.contactor_cost
        == num_contactors
        * pyo.units.convert(
            (
                parameter_blk.contactor_cost_coeff[3]
                * (pyo.units.m**3) ** -3
                * unit_contactor_volume**3
                + parameter_blk.contactor_cost_coeff[2]
                * (pyo.units.m**3) ** -2
                * unit_contactor_volume**2
                + parameter_blk.contactor_cost_coeff[1]
                * (pyo.units.m**3) ** -1
                * unit_contactor_volume**1
                + parameter_blk.contactor_cost_coeff[0]
            )
            * pyo.units.USD_2020,
            to_units=blk.costing_package.base_currency,
        )
    )

    blk.bed_mass_gac_ref_constraint = pyo.Constraint(
        expr=blk.bed_mass_gac_ref
        == smooth_min(
            parameter_blk.bed_mass_max_ref / pyo.units.kg,
            pyo.units.convert(blk.unit_model.bed_mass_gac, to_units=pyo.units.kg)
            / pyo.units.kg,
        )
        * pyo.units.kg
    )
    blk.adsorbent_unit_cost_constraint = pyo.Constraint(
        expr=blk.adsorbent_unit_cost
        == pyo.units.convert(
            parameter_blk.adsorbent_unit_cost_coeff[0]
            * pyo.exp(
                blk.bed_mass_gac_ref
                * pyo.units.kg**-1
                * parameter_blk.adsorbent_unit_cost_coeff[1]
            )
            * pyo.units.USD_2020
            * pyo.units.kg**-1,
            to_units=blk.costing_package.base_currency * pyo.units.kg**-1,
        )
    )
    blk.adsorbent_cost_constraint = pyo.Constraint(
        expr=blk.adsorbent_cost == blk.adsorbent_unit_cost * blk.unit_model.bed_mass_gac
    )

    blk.other_process_cost_constraint = pyo.Constraint(
        expr=blk.other_process_cost
        == pyo.units.convert(
            (
                parameter_blk.other_cost_param[0]
                * (total_bed_volume * pyo.units.m**-3)
                ** parameter_blk.other_cost_param[1]
            )
            * pyo.units.USD_2020,
            to_units=blk.costing_package.base_currency,
        )
    )

    make_fixed_operating_cost_var(blk)

    blk.gac_regen_cost = pyo.Var(
        initialize=1e5,
        domain=pyo.NonNegativeReals,
        units=blk.costing_package.base_currency / blk.costing_package.base_period,
        doc="Cost to regenerate spent GAC adsorbent",
    )
    blk.gac_makeup_cost = pyo.Var(
        initialize=1e5,
        domain=pyo.NonNegativeReals,
        units=blk.costing_package.base_currency / blk.costing_package.base_period,
        doc="Cost to makeup spent GAC adsorbent with fresh adsorbent",
    )

    blk.tank_cost = pyo.Var(
        initialize=1e5,
        domain=pyo.NonNegativeReals,
        units=blk.costing_package.base_currency,
        doc="",
    )

    blk.furnace_cost = pyo.Var(
        initialize=1e5,
        domain=pyo.NonNegativeReals,
        units=blk.costing_package.base_currency,
        doc="",
    )

    blk.transport_cost = pyo.Var(
        initialize=1e5,
        domain=pyo.NonNegativeReals,
        units=blk.costing_package.base_currency / blk.costing_package.base_period,
        doc="",
    )

    blk.disposal_cost = pyo.Var(
        initialize=1e5,
        domain=pyo.NonNegativeReals,
        units=blk.costing_package.base_currency / blk.costing_package.base_period,
        doc="",
    )

    blk.mlc_furnace_offset = pyo.Var(
        initialize=1e5,
        domain=pyo.NonNegativeReals,
        units=blk.costing_package.base_currency / blk.costing_package.base_period,
        doc="",
    )
    blk.mlc_furnace_offset.fix(0)

    if regen_option != "watertap":

        blk.gac_mass_annual = pyo.Var(
            initialize=1e5,
            domain=pyo.NonNegativeReals,
            units=pyo.units.kg / pyo.units.year,
            doc="",
        )
        blk.gac_mass_annual_constraint = pyo.Constraint(
            expr=blk.gac_mass_annual
            == pyo.units.convert(
                blk.unit_model.gac_usage_rate,
                to_units=pyo.units.kg / pyo.units.year,
            )
        )

        blk.makeup_mass_annual = pyo.Var(
            initialize=1e5,
            domain=pyo.NonNegativeReals,
            units=pyo.units.kg / pyo.units.year,
            doc="",
        )
        blk.makeup_mass_annual_constraint = pyo.Constraint(
            expr=blk.makeup_mass_annual
            == (1 - parameter_blk.regen_frac) * blk.gac_mass_annual
        )

        blk.makeup_unit_cost_epa = pyo.Var(
            initialize=4,
            domain=pyo.NonNegativeReals,
            units=pyo.units.USD_2021 / pyo.units.kg,
            doc="",
        )
        blk.makeup_mass_ref = pyo.Var(
            initialize=1e5,
            domain=pyo.NonNegativeReals,
            units=pyo.units.kg,
            doc="",
        )
        blk.makeup_mass_ref_constraint = pyo.Constraint(
            expr=blk.makeup_mass_ref
            == smooth_min(
                parameter_blk.bed_mass_max_ref / pyo.units.kg,
                blk.makeup_mass_annual * pyo.units.year / pyo.units.kg,
            )
            * pyo.units.kg
        )
        blk.makeup_unit_cost_epa_constraint = pyo.Constraint(
            expr=blk.makeup_unit_cost_epa
            == parameter_blk.makeup_unit_cost_epa_coeff
            * pyo.exp(parameter_blk.makeup_unit_cost_epa_exp * blk.makeup_mass_ref)
        )

        blk.gac_makeup_cost_constraint = pyo.Constraint(
            expr=blk.gac_makeup_cost
            == pyo.units.convert(
                blk.makeup_unit_cost_epa * blk.makeup_mass_annual,
                to_units=blk.costing_package.base_currency / blk.costing_package.base_period,
            )
        )

        blk.regen_mass_annual = pyo.Var(
            initialize=1e5,
            domain=pyo.NonNegativeReals,
            units=pyo.units.kg / pyo.units.year,
            doc="",
        )
        blk.regen_mass_annual_constraint = pyo.Constraint(
            expr=blk.regen_mass_annual
            == parameter_blk.regen_frac * blk.gac_mass_annual
        )

        blk.regen_unit_cost_epa = pyo.Var(
            initialize=4,
            domain=pyo.NonNegativeReals,
            units=pyo.units.USD_2021 / pyo.units.kg,
            doc="",
        )
        blk.regen_mass_ref = pyo.Var(
            initialize=1e5,
            domain=pyo.NonNegativeReals,
            units=pyo.units.kg,
            doc="",
        )
        blk.regen_mass_ref_constraint = pyo.Constraint(
            expr=blk.regen_mass_ref
            == smooth_min(
                parameter_blk.bed_mass_max_ref / pyo.units.kg,
                blk.regen_mass_annual * pyo.units.year / pyo.units.kg,
            )
            * pyo.units.kg
        )
        blk.regen_unit_cost_epa_constraint = pyo.Constraint(
            expr=blk.regen_unit_cost_epa
            == parameter_blk.regen_unit_cost_epa_coeff
            * pyo.exp(parameter_blk.regen_unit_cost_epa_exp * blk.regen_mass_ref)
        )

        blk.tank_volume = pyo.Var(
            initialize=1e5,
            domain=pyo.NonNegativeReals,
            units=pyo.units.gal,
            doc=""
        )
        blk.tank_volume_constraint = pyo.Constraint(
            expr=blk.tank_volume
            == pyo.units.convert(
                1.33 * unit_contactor_volume,
                to_units=pyo.units.gal,
            )
        )

        if regen_option in ["disposal_nonhaz", "disposal_haz"]:
            n_tanks = 2
        else:
            n_tanks = 3

        blk.tank_cost_constraint = pyo.Constraint(
            expr=blk.tank_cost
            == pyo.units.convert(
                n_tanks * parameter_blk.tank_cost_coeff
                * (blk.tank_volume / pyo.units.gal) ** parameter_blk.tank_cost_exp,
                to_units=blk.costing_package.base_currency,
            )
        )

        blk.n_trucks = pyo.Var(
            initialize=1,
            domain=pyo.PositiveIntegers,
            units=pyo.units.dimensionless,
            doc="",
        )
        blk.n_trucks.fix(1)

        blk.shipments = pyo.Var(
            initialize=1,
            domain=pyo.NonNegativeReals,
            units=1 / pyo.units.year,
            doc="",
        )
        blk.shipments_constraint = pyo.Constraint(
            expr=blk.shipments
            == pyo.units.convert(
                blk.n_trucks / blk.unit_model.operational_time,
                to_units=1 / pyo.units.year,
            )
        )

        if regen_option == "onsite":

            blk.transport_cost.fix(0)
            blk.disposal_cost.fix(0)
            blk.mlc_furnace_offset.unfix()

            blk.mlc_furnace_offset_constraint = pyo.Constraint(
                expr=blk.mlc_furnace_offset
                == pyo.units.convert(
                    blk.costing_package.maintenance_labor_chemical_factor
                    * blk.costing_package.TIC * blk.furnace_cost,
                    to_units=blk.costing_package.base_currency / blk.costing_package.base_period
                )
            )

            blk.regen_capacity = pyo.Var(
                initialize=1e5,
                domain=pyo.NonNegativeReals,
                units=pyo.units.lb / pyo.units.day,
                doc="",
            )
            blk.regen_capacity_constraint = pyo.Constraint(
                expr=blk.regen_capacity
                == pyo.units.convert(
                    blk.gac_mass_annual,
                    to_units=pyo.units.lb / pyo.units.day,
                ) / 0.85
            )

            blk.furnace_cost_constraint = pyo.Constraint(
                expr=blk.furnace_cost
                == pyo.units.convert(
                    parameter_blk.furnace_cost_coeff *
                    (blk.regen_capacity / (pyo.units.lb/pyo.units.day))
                     ** parameter_blk.furnace_cost_exp,
                    to_units=blk.costing_package.base_currency,
                )
            )

            blk.gac_regen_cost_constraint = pyo.Constraint(
                expr=blk.gac_regen_cost
                == pyo.units.convert(
                    ## material [USD/yr]
                    parameter_blk.onsite_material_cost_coeff
                    * (blk.regen_capacity / (pyo.units.lb/pyo.units.day))
                    ** parameter_blk.onsite_material_cost_exp
                    ## labor [hr/yr * USD/hr]
                    + parameter_blk.onsite_labor_hours_coeff
                    * (blk.regen_capacity / (pyo.units.lb/pyo.units.day))
                    ** parameter_blk.onsite_labor_hours_exp
                    * parameter_blk.onsite_labor_cost
                    ## electricity [kWh/yr * USD/kWh]
                    + parameter_blk.onsite_elec_use_coeff
                    * (blk.regen_capacity / (pyo.units.lb/pyo.units.day))
                    ** parameter_blk.onsite_elec_use_exp
                    * parameter_blk.onsite_elec_unit_cost
                    ## gas [therm/yr * USD/therm]
                    + parameter_blk.onsite_gas_use_coeff
                    * (blk.regen_capacity / (pyo.units.lb/pyo.units.day))
                    * parameter_blk.onsite_gas_unit_cost,
                    to_units=blk.costing_package.base_currency / blk.costing_package.base_period,
                )
            )

        elif regen_option == "offsite_nonhaz":

            blk.furnace_cost.fix(0)
            blk.transport_cost.fix(0)
            blk.disposal_cost.fix(0)

            blk.gac_regen_cost_constraint = pyo.Constraint(
                expr=blk.gac_regen_cost
                     == pyo.units.convert(
                    blk.regen_unit_cost_epa * blk.regen_mass_annual,
                    to_units=blk.costing_package.base_currency / blk.costing_package.base_period,
                )
            )

        elif regen_option == "offsite_haz":

            blk.furnace_cost.fix(0)
            blk.disposal_cost.fix(0)

            blk.truck_capacity_constraint = pyo.Constraint(
                expr=pyo.units.convert(
                    parameter_blk.regen_frac * blk.unit_model.bed_mass_gac,
                    to_units=pyo.units.ton,
                )
                <= parameter_blk.max_waste_ship * blk.n_trucks
            )

            usd_per_year = pyo.units.USD_2021 / pyo.units.year
            blk.transport_cost_constraint = pyo.Constraint(
                expr=blk.transport_cost
                == pyo.units.convert(
                    smooth_max(
                        pyo.units.convert(
                            blk.shipments * parameter_blk.transport_min_charge,
                            to_units=usd_per_year,
                        ) / usd_per_year,
                        pyo.units.convert(
                            blk.regen_mass_annual * parameter_blk.transport_distance_haz
                            * parameter_blk.transport_unit_cost_haz,
                            to_units=usd_per_year,
                        ) / usd_per_year,
                    )
                    * usd_per_year,
                    to_units=blk.costing_package.base_currency / blk.costing_package.base_period,
                )
            )

            blk.gac_regen_cost_constraint = pyo.Constraint(
                expr=blk.gac_regen_cost
                     == pyo.units.convert(
                    blk.regen_unit_cost_epa * blk.regen_mass_annual,
                    to_units=blk.costing_package.base_currency / blk.costing_package.base_period,
                )
            )

        elif regen_option == "disposal_nonhaz":

            blk.furnace_cost.fix(0)
            blk.gac_regen_cost.fix(0)

            blk.transport_cost_constraint = pyo.Constraint(
                expr=blk.transport_cost
                == pyo.units.convert(
                    blk.gac_mass_annual * parameter_blk.transport_distance_nonhaz
                    * parameter_blk.transport_unit_cost_nonhaz,
                    to_units=blk.costing_package.base_currency / blk.costing_package.base_period,
                )
            )

            blk.disposal_cost_constraint = pyo.Constraint(
                expr=blk.disposal_cost
                == pyo.units.convert(
                    blk.gac_mass_annual * parameter_blk.disposal_unit_cost_nonhaz,
                    to_units=blk.costing_package.base_currency / blk.costing_package.base_period,
                )
            )

        elif regen_option == "disposal_haz":

            blk.furnace_cost.fix(0)
            blk.gac_regen_cost.fix(0)

            blk.truck_capacity_constraint = pyo.Constraint(
                expr=pyo.units.convert(
                    blk.unit_model.bed_mass_gac,
                    to_units=pyo.units.ton,
                )
                <= parameter_blk.max_waste_ship * blk.n_trucks
            )

            usd_per_year = pyo.units.USD_2021 / pyo.units.year
            blk.transport_cost_constraint = pyo.Constraint(
                expr=blk.transport_cost
                == pyo.units.convert(
                    smooth_max(
                        pyo.units.convert(
                            blk.shipments * parameter_blk.transport_min_charge,
                            to_units=usd_per_year,
                        ) / usd_per_year,
                        pyo.units.convert(
                            blk.gac_mass_annual * parameter_blk.transport_distance_haz
                            * parameter_blk.transport_unit_cost_haz,
                            to_units=usd_per_year,
                        ) / usd_per_year,
                    )
                    * usd_per_year,
                    to_units=blk.costing_package.base_currency / blk.costing_package.base_period,
                )
            )

            blk.disposal_cost_constraint = pyo.Constraint(
                expr=blk.disposal_cost
                == pyo.units.convert(
                    blk.gac_mass_annual * parameter_blk.disposal_unit_cost_haz,
                    to_units=blk.costing_package.base_currency / blk.costing_package.base_period,
                )
            )

    if regen_option == "watertap":

        blk.furnace_cost.fix(0)
        blk.tank_cost.fix(0)
        blk.transport_cost.fix(0)
        blk.disposal_cost.fix(0)

        blk.gac_regen_cost_constraint = pyo.Constraint(
            expr=blk.gac_regen_cost
            == pyo.units.convert(
                (
                    parameter_blk.regen_unit_cost
                    * (parameter_blk.regen_frac * blk.unit_model.gac_usage_rate)
                ),
                to_units=blk.costing_package.base_currency
                / blk.costing_package.base_period,
            )
        )
        blk.gac_makeup_cost_constraint = pyo.Constraint(
            expr=blk.gac_makeup_cost
            == pyo.units.convert(
                (
                    parameter_blk.makeup_unit_cost
                    * ((1 - parameter_blk.regen_frac) * blk.unit_model.gac_usage_rate)
                ),
                to_units=blk.costing_package.base_currency
                / blk.costing_package.base_period,
            )
        )

    blk.costing_package.add_cost_factor(blk, "TIC")
    blk.capital_cost_constraint = pyo.Constraint(
        expr=blk.capital_cost
             == blk.cost_factor
             * (blk.contactor_cost + blk.adsorbent_cost + blk.other_process_cost + blk.tank_cost + blk.furnace_cost)
    )
    blk.fixed_operating_cost_constraint = pyo.Constraint(
        expr=blk.fixed_operating_cost == blk.gac_regen_cost + blk.gac_makeup_cost
             + blk.transport_cost + blk.disposal_cost
             - blk.mlc_furnace_offset
    )

    blk.energy_consumption_constraint = pyo.Constraint(
        expr=pyo.units.convert(blk.energy_consumption, to_units=pyo.units.kW)
             == pyo.units.kW
             * (
                     parameter_blk.energy_consumption_coeff[2]
                     * total_bed_volume ** 2
                     * (pyo.units.m ** 3) ** -2
                     + parameter_blk.energy_consumption_coeff[1]
                     * total_bed_volume
                     * (pyo.units.m ** 3) ** -1
                     + parameter_blk.energy_consumption_coeff[0]
             )
    )
    blk.costing_package.cost_flow(
        pyo.units.convert(blk.energy_consumption, to_units=pyo.units.kW),
        "electricity",
    )
