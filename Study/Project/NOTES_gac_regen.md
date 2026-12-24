# GAC regen costing & optimization: 진행 노트

> 다른 컴퓨터에서 이어서 작업할 때 이 파일부터 읽기.
> Claude에게: "Study/Project/NOTES_gac_regen.md 읽고 이어서 하자"

## 0. 작업 방식
- **코드는 내가 직접 짠다.** Claude는 가이드, 리뷰, 설명만 한다. 내 파일을 대신 수정하지 않는다. scratch 폴더에서 테스트하는 건 괜찮다.
- 줄 번호를 말하기 전에 항상 파일을 새로 읽는다. 내가 실시간으로 수정하고 있기 때문이다.
- 커밋과 push는 내가 요청할 때만 한다.
- 브랜치: `WaterTAP-Study`. remote가 `https://github.com/SeoYeonChoi33/watertap.git`로 이전됨 (`git remote set-url origin ...`으로 바꿔도 됨).
- conda 환경: `watertap-dev`

## 1. 전체 방향
- 변수와 식은 **WaterTAP 원본을 직접 수정해서** 넣는다. 고칠 파일은 `watertap/costing/unit_models/gac.py`이고, 필요할 때만 `watertap/unit_models/gac.py`도 고친다.
- flowsheet(`Study/Project/gac_optimization.py`)는 최대한 깔끔하게 둔다. build, fix, 범위, objective, 반복문만 넣는다.
  - flowsheet는 d425f08b 버전(최적화 이전)으로 되돌려 둔 상태이고, 새로 짤 예정이다.
  - 예전 최적화 코드(unit_width/unit_area, j 반복문 등)는 커밋 6c984079, 7960c2d8에 남아 있다.
- 원본을 직접 고치므로 upstream 업데이트는 `git fetch upstream && git merge upstream/main`으로 받는다.
- 기존 테스트가 깨질 수 있다: `watertap/unit_models/tests/test_gac.py`, `watertap/costing/unit_models/tests/test_gac.py`

### 어디에 무엇을 넣나
| 종류 | 위치 |
|---|---|
| 항상 성립하는 관계식, 비용 식 | unit / costing model |
| 변수 범위, fix/unfix, objective, 정수 반복문 | flowsheet |
| Q에 따라 고르는 값 (h 8/6 ft, redundant, C_labor) | flowsheet. **feed를 fix한 뒤에** 정한다 |
| regen_frac | flowsheet에서 옵션별로 fix. costing 식은 `parameter_blk.regen_frac`을 그대로 쓴다 (아래 "flowsheet 짤 때 할 일" 참고) |

## 2. 현재 진행 상황
**regen costing은 끝났다 (커밋 645805e9). 지금 할 일: bed CAPEX 수정 (§6 참고).** 그다음 doc 채우기 → flowsheet/최적화.

- [x] **1단계** `regen_option` 전달 경로 (커밋 6ca168e9)
  - `cost_gac(blk, contactor_type, regen_option="watertap")` → `cost_gac_{pressure,gravity}(blk, regen_option="watertap")` → `_cost_gac(blk, parameter_blk, regen_option)`
  - 허용 값: `"watertap"`(기본, WaterTAP 원래 방식), `"onsite"`, `"offsite_nonhaz"`, `"offsite_haz"`, `"disposal_nonhaz"`, `"disposal_haz"`. 이 외의 값은 `ConfigurationError`로 막는다.
  - reference flowsheet `python watertap/flowsheets/gac/gac.py`가 LCOW **0.5636**으로 그대로 나오는 것 확인.
- [x] **2단계** 파라미터 블록에 계수 넣기
- [x] **3단계** `_cost_gac` 안에 공통 중간값 (Var + Constraint로 작성, tank_cost까지)
- [x] **4단계** 옵션별 식 6개 전부 완료: offsite_nonhaz → disposal_nonhaz → haz 두 개 → onsite (+ MLC furnace 보정)
  - reference(pressure, USD_2021) 검증 LCOW: watertap 0.5636, offsite_nonhaz 0.3699, onsite 0.3910, offsite_haz 0.3967, disposal_nonhaz 0.4479, disposal_haz 0.5006
- [x] 테스트용 flowsheet: 설계 고정으로 6개 옵션 비교 (2026-12-23)
  - 조건: gravity, 1 MGD, EBCT 600 s, h 8 ft, j=1, redundant 1, placeholder solute, cphsdm "input", USD_2023
  - LCOW: offsite_nonhaz 0.475 < onsite 0.499 < offsite_haz 0.506 < disposal_nonhaz 0.563 < disposal_haz 0.623 < watertap 0.694
  - USD_2021 대비 모든 값이 1.127배 (CEPCI 2023/2021) → 환산이 전 항목에 고르게 적용됨

### 2단계: 파라미터 블록 (`_build_gac_cost_param_block`, `energy_consumption_coeff` 아래)
- 파라미터 블록은 contactor type마다 **하나만 만들어지고 공유**된다 (`m.fs.costing.gac_gravity`).
- `regen_option`을 모르는 곳이라 여기서는 분기할 수 없다. 옵션 5개에 필요한 값을 **전부 만들어 두고**, 어느 걸 쓸지는 `_cost_gac`에서 if문으로 고른다.
- 데코레이터(`register_costing_parameter_block`)가 블록 안의 **모든 Var를 자동으로 fix**한다. 그래서 DOF가 늘지 않고, flowsheet에서 `.fix(값)`으로 값을 바꿀 수 있다.
- 기존 WaterTAP regen 식과 Var(`regen_frac`, `regen_unit_cost`, `makeup_unit_cost`, `gac_regen_cost`, `gac_makeup_cost`)는 **지우지 않는다.**
  - `gac.py` reference flowsheet, `gac_ui.py`, `dye_desalination.py`, 테스트가 이것들을 쓴다.
  - `"watertap"` 옵션 분기로 남겨 두고, 비교 기준으로도 쓴다.
  - `gac_regen_cost`와 `gac_makeup_cost`는 이름을 재사용하고, 옵션에 따라 constraint 식만 다르게 만든다.

**방식**
- 단가, 거리, 무게: 단위를 붙인 Var
- 회귀식: 계수 `_coeff`(결과 단위를 붙임)와 지수 `_exp`(무차원)를 따로 만든다
- 기존 개념과 겹치면 `_epa`를 붙이고, haz 구분은 `_haz` / `_nonhaz`를 맨 뒤에 붙인다

| 이름 | 값 | units |
|---|---|---|
| `makeup_unit_cost_epa_coeff` / `_exp` | 4.6333 / −1.2427e-5 | USD_2021/kg / kg⁻¹ |
| `regen_unit_cost_epa_coeff` / `_exp` | 4.3914 / −2.9154e-5 | USD_2021/kg / kg⁻¹ |
| `tank_cost_coeff` / `_exp` | 308.94 / 0.5015 | USD_2021 (연도 확인 필요) / 무차원 |
| `furnace_cost_coeff` / `_exp` | 97378.2 / 0.3834 | USD_2021 (연도 확인 필요) / 무차원 |
| `onsite_material_cost_coeff` / `_exp` | 8451.4 / 0.2017 | USD_2021/yr (연도 확인 필요, 2000 추정) / 무차원 |
| `onsite_labor_hours_coeff` / `_exp` | 2.2515 / 0.7554 | hr/yr / 무차원 |
| `onsite_elec_use_coeff` / `_exp` | 9.1217 / 1.0475 | kWh/yr / 무차원 |
| `onsite_gas_use_coeff` | 28.161 | therm/yr |
| `labor_unit_cost` | 45.51 (flowsheet에서 Q 구간 보고 fix) | USD_2021/hr |
| `onsite_elec_unit_cost` | 0.11 | USD_2021/kWh |
| `gas_unit_cost` | 0.5786 | USD_2021/therm |
| `transport_unit_cost_nonhaz` / `_haz` | 0.212 / 0.283 | USD_2021/(ton·mi) |
| `transport_distance_nonhaz` / `_haz` | 10 / 200 | mi |
| `transport_min_charge` | 3392 | USD_2021 / shipment |
| `max_waste_ship` | 18 | ton |
| `disposal_unit_cost_nonhaz` / `_haz` | 110.04 / 363.41 | USD_2021/ton |
| (재사용) `bed_mass_max_ref` | 18143.7 kg (= 40,000 lb) | 기존 |

- **설계 가정값 1.33과 1.177은 파라미터로 만들지 않는다.** sensitivity를 하지 않으므로 `_cost_gac` 안에 이름 붙인 파이썬 상수로 두고 바로 곱한다.
  - `tank_volume_factor = 1.33` (bed volume → tank volume)
  - `regen_capacity_factor = 1.0 / 0.85` (= 1.177, 여유 용량 1.0 / furnace 연간 가동률 0.85)
- Pyomo 단위: `ton`(short ton = 907.18 kg), `mi`, `lb`, `gal`, `kWh`, `therm`, `hr`, `year`, `day`, `ft`. 통화는 `USD_2000`~`USD_2023`만 있다 (2024 이후 없음).
- 확인 방법: 다 넣은 뒤 `python watertap/flowsheets/gac/gac.py`를 돌려서 LCOW 0.5636이 그대로 나오면 된다.

## 3. regen 옵션 비용 식 (EPA WBS 기반, USD2021)
공통 기호:
- ṁ_gac: `gac_usage_rate` (kg/s). 연간 양으로 변환해서 쓴다.
- freq = 1/`operational_time`
- V_bed = `bed_volume / num_contactors_op` (contactor 하나의 GAC 부피)
- V_storage[gal] = 1.33 × V_bed(gal로 변환)
- regen_capacity[lb/day] = ṁ_gac(lb/day) × 1.177

### On-site (f_regen 0.9)
- **CAPEX:**
  - furnace `97378.2 × cap^0.3834`
  - tank 3개 `3 × 308.94 × V_storage^0.5015`
- **OPEX:**
  - makeup `(1−f)·ṁ·C_unit,gac`
  - material `8451.4·cap^0.2017`
  - labor `2.2515·cap^0.7554 [hr/yr] × C_labor`
  - 전기 `9.1217·cap^1.0475 [kWh/yr] × 0.11`
  - gas `28.161·cap [therm/yr] × 0.5786`

### Off-site non-haz (f 0.7)
- **CAPEX:** tank 3개
- **OPEX:** makeup `(1−f)·ṁ·C_unit,gac` + regen `f·ṁ·C_regen`. 운송비는 regen 단가에 포함돼서 0.

### Off-site haz (f 0.7)
non-haz와 같고, 운송비가 추가된다:
`MAX(shipments × 3392, f·ṁ[ton/yr] × 200 mi × 0.283)`

### Disposal non-haz
- **CAPEX:** tank 2개
- **OPEX:**
  - makeup `ṁ·C_unit,gac`
  - 처분 `ṁ[ton/yr] × 110.04`
  - 운송 `ṁ[ton/yr] × 10 mi × 0.212`

### Disposal haz
- **CAPEX:** tank 2개
- **OPEX:**
  - makeup `ṁ·C_unit,gac`
  - 처분 `ṁ[ton/yr] × 363.41`
  - 운송 `MAX(shipments × 3392, ṁ[ton/yr] × 200 mi × 0.283)`

### 단가 회귀식
- **C_unit,gac** = `4.6333·e^(−1.2427e-5·x)`, x = min((1−f)·ṁ[kg/yr], 18143.7 kg)
- **C_regen** = `4.3914·e^(−2.9154e-5·x)`, x = min(f·ṁ[kg/yr], 18143.7 kg)
- x는 **연간 양**이 맞다 (확인함). 40,000 lb 이상에서는 규모의 경제가 더 이상 작용하지 않는다.
- 1 MGD에서는 on-site makeup을 빼면 모두 상한에 걸려서, 단가가 사실상 상수가 된다.

### C_labor (flowsheet에서 Q로 골라 fix)
| Q (MGD) | 유효 단가 ($/hr) |
|---|---|
| Q < 0.741 | 45.51 (외삽) |
| 0.741–2.1521 | 45.51 |
| 2.1521–7.3651 | 49.16 |
| 7.3651–22.6141 | 51.93 |
| 22.6141–75.07 | 59.22 |
| > 75.07 | 59.22 (외삽) |

### Shipments
- spent_media(1회 양):
  - off-site: `f·ṁ[ton/yr] / freq`
  - disposal: `ṁ[ton/yr] / freq`
- shipments = `ceil(spent_media / 18 ton) × freq`

### 미분할 수 없는 항목 처리
- **min:** `smooth_min` (WaterTAP도 초기 충전 단가에 이미 쓰고 있음)
- **max:** `smooth_max`. 1 MGD haz에서는 최소 운송비 쪽이 약 7배 크다.
- **ceil:** 정수 k를 fix하고 `spent_media ≤ 18 ton × k`, `shipments = k × freq`로 쓴다. k = 1, 2, 3을 반복해서 풀고 가장 싼 걸 고른다. EBCT 범위 안에서 ceil 값이 1→2로 바뀐다 (off-site는 EBCT 약 1180 s, disposal은 약 830 s에서).

### 단위 주의
- `a·x^b`는 `(x / (lb/day))**b`처럼 밑을 무차원으로 만든 뒤 지수를 붙인다.
- **전기:** WaterTAP의 `cost_flow("electricity")`는 flowsheet 단가 0.07을 쓴다. on-site furnace 전기(0.11)는 `cost_flow`가 아니라 OPEX 식에 직접 넣는다.
- 초기 충전 CAPEX(`adsorbent_cost`)는 **WaterTAP 식을 그대로** 둔다. 바꾸는 건 regen뿐이고, 단가식 차이는 나중에 sensitivity analysis에서 다룬다.

### 아직 안 정한 것
- **USD 연도:** EPA 문서 기준 전부 USD_2021로 확정 (2026-11-30).
### 결정: TIC
- WaterTAP TIC(기본 2.0)는 **간접비 계수**다 (`add_cost_factor`: "indirect capital cost multiplier"). EPA furnace, tank 비용은 설치, 운송, O&P를 포함한 **직접비**다.
- 그래서 tank와 furnace도 기존 괄호 안에 더해서 TIC를 곱한다: `capital_cost = TIC × (contactor + adsorbent + other + tank + furnace)`. 이중 계산이 아니다.
- TIC 2.0은 EPA 간접비 비율(약 1.47)보다 크지만, EPA와 절대값을 비교하는 연구가 아니므로 **sensitivity는 하지 않는다.**
- 나중에 contactor 회귀식을 새로 만들 때도 EPA **직접비**로 회귀한다 (TIC와 겹치지 않게).

### 결정: maintenance factor 중복 처리
- WaterTAP은 `maintenance_labor_chemical_factor`(0.03/yr) × `aggregate_capital_cost`(TIC가 곱해진 값의 합)를 OPEX에 자동으로 더한다.
- **EPA가 별도 O&M을 주는 설비(on-site furnace)만 3%를 빼고 EPA 방식만 쓴다.** tank는 EPA O&M이 없으므로 3%를 그대로 둔다 (논의 끝).
- 구현(완료): `mlc_furnace_offset` Var를 만들고 기본 `fix(0)`, on-site에서만 `unfix()` + `== convert(maintenance_labor_chemical_factor × costing_package.TIC × furnace_cost)`. `fixed_operating_cost`에서 뺀다. (`blk.cost_factor`는 맨 아래 `add_cost_factor`에서 생겨서 on-site 분기 시점엔 없다 → `costing_package.TIC`를 직접 씀) 전역 factor를 건드리지 않으니 `"watertap"` 옵션과 reference flowsheet는 그대로다.
- base_currency: **USD_2023으로 통일하기로 함.** ⚠️ `base_currency`는 반드시 `UnitModelCostingBlock`을 만들기 **전에** 정해야 한다 (만든 뒤에 바꾸면 반영되지 않음). 지금 `add_costing`의 자리가 맞다. costing 코드는 그대로 두고, flowsheet에서 `m.fs.costing.base_currency = pyo.units.USD_2023` 한 줄만 바꾼다 (B 방식: EPA 중간값은 USD_2021, 최종 비용 Var에서 base_currency로 convert).

## 4. 최적화 (보류. regen costing을 끝낸 뒤에)
- **변수:** EBCT (456–1560 s), n_op = j (정수)
- **gravity:** h(bed_length) 고정. Q ≥ 1 MGD면 8 ft, 1 MGD 미만이면 6 ft. 직렬 i = 1.
- **contactor 개수:** `bed_area = j × unit_area`, `unit_area = width²`. 총 개수 = j + redundant (Q < 10 MGD면 1, Q ≥ 10 MGD면 2).
- **n_op는 공정 성능에 영향이 없다** (velocity, kf, BV 모두 그대로). costing에만 영향을 준다. 최적 n_op는 Q × EBCT, redundant, 비용 곡선, width 범위로 정해지고, 1/n과 kf는 최적 EBCT를 거쳐 간접적으로만 영향을 준다.
- **정수 처리:** j 반복문. 20번 푸는 데 약 2초라 충분히 빠르다. 반복 전에 가능한 j 범위를 미리 계산해서 infeasible한 j는 건너뛴다.
  - j_min = ceil(Q·EBCT_min / (h·A_max)), j_max = floor(Q·EBCT_max / (h·A_min))
- **sweep 범위 후보:** 1–75 MGD, j 상한 약 30

### 결정: 새 bed CAPEX 적용 범위와 식 (2026-12-23)
- **조건:** `gravity` 이고 `regen_option != "watertap"`일 때만 새 식. `"watertap"` 옵션과 pressure는 WaterTAP 원래 식 그대로 (reference 0.5636 유지).
- `_cost_gac`에 `contactor_type`을 넘겨서 분기한다 (regen_option 넘긴 것과 같은 경로).
- 새 식은 `contactor_cost`만 대체한다 (WaterTAP contactor 식이 원래 EPA 콘크리트 + 부속장비를 묶어 회귀한 것). `other_process_cost`는 그대로.
- 설계 가정 (파라미터 블록에 둠): wall thickness t = 1 ft, bed expansion 0.5, freeboard 2 ft
  - w = sqrt(bed_area / n_op), n = n_op + n_red, h = bed_length × (1 + 0.5) + 2 ft
- Concrete = V × 739.61 USD_2021/yd³, V[ft³] = (w+2t)((n+1)t + nw)(h+t) − n·h·w²
- Internals = internals_1 + (n−1)·internals_add + n·backwash
  - internals_1, internals_add = x0 + x1·A + x2·A² + x3·A³ (A = w², ft²)
    - internals_1: 47002.72, 52.0904, 0.013916018, −5.629e-6 (A ≈ 2,764 ft², w ≈ 52.6 ft에서 최대 → 폭 상한 30–40 ft 안에서는 괜찮음)
    - internals_add: 1888.96, 66.7589, −0.031620272, 0.000025666 (계속 증가)
  - backwash = 33696.4 · e^(0.059382·w), w in ft
- **Redundant GAC 충전:** adsorbent_cost = 단가 × bed_mass_gac × (n/n_op). 단가를 정하는 `bed_mass_gac_ref`(smooth_min)도 총 충전량으로.

### bed(contactor) 비용식 문제 → 나중에 직접 회귀식을 새로 구할 예정
- WaterTAP gravity: `f(V) = 75131.3 + 735.55·V − 1.01827·V²` (USD2020, V = contactor 1기 부피 m³)
  - V ≈ 361 m³에서 최대이고, 그보다 크면 오히려 싸진다. V ≈ 813 m³ 이상이면 음수가 된다.
  - WaterTAP 문서에는 유효 범위가 없다. "상용 가능한 크기가 되도록 사용자가 개수를 정하라"는 말뿐이다.
  - EPA WBS gravity basin은 하나의 식이 아니다. 콘크리트 부피 × 단가에 부속 장비 회귀식을 더한 것인데, WaterTAP이 이걸 하나로 묶어서 회귀했다.
- **크기 상한이 없으면** 약 10–30 MGD부터 최적이 j = 1로 쏠린다 (비현실적).
- **width 상한:** 30 ft(EPA 설계 기준, V ≤ 204 m³) 또는 약 40 ft(h = 8 ft에서 V = 361 m³, 비용 곡선 꼭짓점). 50 ft는 비추천.
- **실제 사례:** 240 MGD 정수장, 50 ft 정사각형 12기, depth 11.5 ft → V_unit 814 m³. WaterTAP 식으로는 비용이 약 0이 되어 재현할 수 없다.
- **EPA WBS 결과의 depth 9.7 ft vs 8 ft 고정:** 원인을 확인해야 한다. 후보는 depth = EBCT × loading rate / 7.48 이거나, basin 전체 높이일 가능성.
- 참고 그림/스크립트 (다른 컴퓨터에는 없음): Claude scratch 폴더의 `bed_capex_heatmap.py`

## 5. 기타 메모
### flowsheet 짤 때 할 일: regen_frac을 dict로 fix
- 지금 flowsheet는 `regen_frac.fix(0.7)`로 고정돼 있다. disposal인데 0으로 안 바꾸면 **에러 없이 틀린 값**이 나온다 (disposal_nonhaz LCOW 0.206, 맞는 값 0.448).
- costing 안에서 fix하는 방법은 쓰지 않기로 했다. flowsheet의 `fix(0.7)`이 costing 블록을 만든 뒤에 실행돼서 덮어쓰고, 파라미터 블록은 같은 종류의 GAC unit이 함께 쓰기 때문이다.
- 그래서 flowsheet에서 옵션과 regen_frac을 dict 하나로 묶는다 (watertap 포함 6개 전부):
  ```python
  regen_frac = {
      "watertap": 0.7,
      "onsite": 0.9,
      "offsite_nonhaz": 0.7,
      "offsite_haz": 0.7,
      "disposal_nonhaz": 0,
      "disposal_haz": 0,
  }
  m.fs.costing.gac_gravity.regen_frac.fix(regen_frac[regen_option])
  ```
- min_ebct 제약은 넣지 않는다. placeholder solute로는 infeasible하다 (surface diffusion 항만으로 약 2684 s > 1560 s). PFAS 데이터를 넣을 때 다시 본다.
- GAC config 철자 `cphsdm_calaculation_method`는 WaterTAP 원본 철자 그대로가 맞다.
- WaterTAPCosting: LCOW = (CAPEX × 0.1 + OPEX) / (Q × 0.9 × 1년)

### flowsheet 짤 때 할 일: C_labor(onsite_labor_cost)를 Q로 골라 fix
- costing에는 기본값 45.51만 두고, 구간 선택은 flowsheet에서 한다 (yaml도 쓰지 않음).
  - costing은 블록을 만들 때 한 번만 실행돼서, 그때 Q를 모르거나 sweep에서 Q가 바뀌어도 다시 고르지 않는다.
  - 식(piecewise)으로 넣으면 계단 모양이라 IPOPT에 안 좋다.
- feed(Q)를 fix한 **직후**에, sweep이면 Q를 바꿀 때마다 같이 부른다. h(8/6 ft), redundant(1/2)도 같은 자리에 모은다.
  ```python
  def labor_cost_for_flow(Q_mgd):
      if Q_mgd < 2.1521:
          return 45.51   # 0.741 미만은 외삽
      elif Q_mgd < 7.3651:
          return 49.16
      elif Q_mgd < 22.6141:
          return 51.93
      else:
          return 59.22   # 75.07 초과는 외삽

  m.fs.costing.gac_gravity.onsite_labor_cost.fix(labor_cost_for_flow(Q_mgd))
  ```

## 6. 핸드오프 (2026-12-24, 컴퓨터 교체 전 대화 정리)

### 지금 코드 상태 (`watertap/costing/unit_models/gac.py`) ⚠️ 작성 중이라 지금은 import가 안 됨
- [x] `contactor_type`을 `_cost_gac`까지 넘김: 83줄 `_cost_gac(blk, parameter_blk, ContactorType.pressure, regen_option)`, 102줄 gravity, 정의 `def _cost_gac(blk, parameter_blk, contactor_type, regen_option)`
- [x] allowed 체크 아래에 `use_epa_bed = contactor_type == ContactorType.gravity and regen_option != "watertap"` (그냥 파이썬 True/False. 아직 안 써서 회색)
- [ ] 파라미터 블록 추가 (`disposal_unit_cost_haz` 아래) — **쓰다 만 상태로 커밋됨**
  - 완료: `basin_thickness`(1 ft), `bed_expansion`(0.5), `basin_freeboard`(2 ft), `concrete_unit_cost`(739.61 USD_2021/yd³)
  - `internals_first_coeff`: **`range(4),`가 빠져 있음** → 인덱스 Var로 만들려면 첫 인자로 `range(4)` 필요
  - `internals_add_coeff = pyo.Var(initialize = )` **미완성 (문법 에러)** → `range(4), initialize={0: 1888.96, 1: 66.7589, 2: -0.031620272, 3: 0.000025666}, units=pyo.units.USD_2021, doc=""`
  - 아직 없음: `internals_backwash_coeff` 33696.4 (USD_2021), `internals_backwash_exp` 0.059382 (무차원)
  - 계수에 음수가 있으니 `domain`은 넣지 않는다. 파라미터 블록 Var는 자동으로 fix된다.
- ⚠️ 18줄 `from scipy._lib.pyprima.cobyla import initialize` — 편집기가 자동으로 넣은 import로 보임. **지워야 함** (scipy 내부 모듈이라 다른 환경에서 깨질 수 있음)
- 확인 방법: `python -c "import watertap.costing.unit_models.gac"` 에러 없음 → `python watertap/flowsheets/gac/gac.py` LCOW 0.5636 그대로

### bed CAPEX 남은 단계 (식은 §4 "결정: 새 bed CAPEX" 참고)
1. 파라미터 블록 마무리 (위 목록)
2. `if use_epa_bed:` 안에서 Var + Constraint (단위는 ft로 맞추고 convert):
   - `basin_width` [ft] = sqrt(bed_area / n_op)  (`unit_contactor_volume`처럼 n_op는 `parameter_blk.num_contactors_op`)
   - `basin_height` [ft] = (1 + bed_expansion) × convert(bed_length, ft) + basin_freeboard  (**bed_length는 m 단위**)
   - `concrete_volume` [yd³] = convert((w+2t)((n+1)t + n·w)(h+t) − n·h·w², yd³), n = n_op + n_red
   - concrete cost = concrete_volume × concrete_unit_cost
   - internals = internals_1(A) + (n−1)·internals_add(A) + n·backwash(w),  A = w²/ft² (무차원), backwash = coeff·exp(exp·w/ft)
   - `contactor_cost == convert(concrete + internals, base_currency)` → 기존 WaterTAP 3차식 constraint는 `else:`로
   - `other_process_cost`는 그대로
3. Redundant GAC 충전: `adsorbent_cost = 단가 × bed_mass_gac × (n/n_op)`, `bed_mass_gac_ref`(smooth_min)도 총 충전량으로 (use_epa_bed일 때만)
4. 검증: reference(pressure) 0.5636 그대로, gravity 6옵션 비교 다시 (`claude_checks/fixed_design_6opt.py`)
5. 그다음: doc="" 채우기 (bed CAPEX 끝난 뒤에 하기로 함), 원하면 black

### flowsheet 짤 때 챙길 것 (`Study/Project/gac_optimization.py`)
- `base_currency = USD_2023` 줄은 **지금 위치(UnitModelCostingBlock 만들기 전)가 맞다.** 만든 뒤에 바꾸면 에러 없이 무시된다.
- **`bed_length.fix(6)`은 6 m(≈19.7 ft)다.** WaterTAP `bed_length` 단위가 m라서. 6 ft면 `fix(6 * 0.3048)`, 8 ft면 `fix(8 * 0.3048)`.
- **fix에는 숫자를 넣는다.** `bed_length.fix(pyo.units.convert(8*ft, m))`처럼 단위 식을 넣었더니 on-site만 infeasible이었다.
- `cphsdm_method="surrogate"`는 placeholder solute(Freundlich 1/n = 0.9)로 안 풀린다. surrogate 학습 범위가 1/n 0.05–0.9라서 경계에 걸림 (1/n 0.8, 0.6은 풀림). placeholder로 테스트할 땐 `"input"`. PFAS 데이터 넣을 때 다시 판단.
- regen_frac dict, C_labor(Q), h 8/6 ft, redundant 1/2(Q<10 / ≥10 MGD)는 feed fix 직후 한 자리에서 (§5)
- n_trucks(k)는 costing에서 PositiveIntegers, 기본 `fix(1)`. haz 옵션에서 트럭 용량 부등식이 infeasible이면 flowsheet에서 k = 1, 2, 3 … 반복해서 가장 싼 것 선택.
- j(n_op) 반복문, EBCT 456–1560 s (§4)

### 이번 대화에서 정리한 개념 (다시 물어보지 않게)
- **blk / parameter_blk / costing_package / unit_model**
  - `_cost_gac`의 `blk` = `m.fs.gac.costing` (unit 하나의 costing 블록)
  - `parameter_blk` = `m.fs.costing.gac_gravity` 또는 `gac_pressure` (공유 파라미터 블록, `_build_gac_cost_param_block`에서는 이걸 `blk`라고 부름)
  - `blk.costing_package` = `m.fs.costing`, `blk.unit_model` = `m.fs.gac`
- **contactor type별 계수가 다른 원리:** `cost_gac_pressure` / `cost_gac_gravity`가 각자 다른 파라미터 블록을 만들고(`register_costing_parameter_block`), `_build_gac_cost_param_block`이 type 보고 계수 dict를 다르게 넣는다. `_cost_gac`는 받은 블록 숫자만 씀. bed CAPEX는 **식 모양**이 달라져서 `contactor_type`을 넘겨야 했다.
- **통화 (B 방식):** EPA 파라미터는 `units=USD_2021`로 박혀 있어서, base_currency를 2023으로 바꿔도 "2021 숫자가 2023인 척"이 되지 않는다. 최종 비용 Var에서 `convert(..., base_currency)`할 때 CEPCI로 환산된다 (USD_2021 → 2023 = 1.127배, 전 항목 동일하게 확인). Pyomo 통화는 USD_2023까지만 있다.
- **Var + Constraint 방식으로 통일** (모델 기존 문법 따라감). Expression도 되지만 안 씀. 쓰지 않는 비용 Var는 `.fix(0)`. 한 분기에서만 쓰는 Var는 "기본 fix(0), 그 분기에서 unfix()" 패턴 (mlc_furnace_offset).
- **파이썬 로컬 변수**(`n_tanks`, `usd_per_year`, `use_epa_bed`)는 모델 구성요소가 아니고 build 때 한 번 계산된다.
- **domain:** NonNegativeReals는 음수가 될 수 없는 비용 Var에 (IPOPT 범위 도움). 음수 계수 파라미터에는 넣지 않는다.
- **initialize 1e5:** 초기 추정값일 뿐, 풀면 바뀐다. 비용 Var는 1e5로 무난.
- **단위:** 지수/exp/smooth_min/max 안에는 무차원만 → `(x / 단위)**지수`, smooth 함수는 단위 떼고 다시 붙이기. `**`가 `*`, `/`보다 먼저 계산됨. Pyomo `ton` = short ton(907.18 kg), `gal`, `yd`, `ft`, `lb`, `therm`(표시 thm), `hr`(표시 h).
- **constraint 이름에 점(.)을 쓰면** 모델에 안 들어간다 (에러 없음) → 언더스코어로.
- **cost_factor:** `add_cost_factor(blk, "TIC")`가 만드는 Expression, 값은 `costing_package.TIC`(2.0). capital_cost = TIC × 직접비 합.
- **MLC 보정 논리:** WaterTAP이 0.03/yr × capital_cost 합을 자동으로 OPEX에 더함 → furnace는 EPA O&M과 이중 계산 → furnace 몫(0.03 × TIC × furnace_cost)을 unit OPEX에서 빼서 상쇄. `gac_regen_cost` 안에서 빼면 음수가 돼서(76,754 > 63,750) 따로 둠.
- **shipments:** `n_trucks / operational_time` (연평균이라 정수 아니어도 됨). 트럭 용량은 부등식 `convert(1회 양, ton) ≤ 18 ton × n_trucks` (Var 필요 없음).
- **bed_mass_gac** = bed 1회 교체 양(spent media). 연간 양 = gac_usage_rate.

### 테스트 스크립트 (repo에 보관: `Study/Project/claude_checks/`)
- `check_opt.py <option>`: reference pressure flowsheet로 옵션 하나 돌려서 비용 항목 출력
- `fixed_design_6opt.py [USD_2023] [옵션...]`: gravity, 1 MGD, EBCT 600 s, 8 ft, j=1, red=1, cphsdm "input"으로 6옵션 비교표 (사용자 flowsheet 소스를 읽어서 base_currency만 바꿔 실행)
- 둘 다 repo 루트(`watertap/`)에서 실행.

### Claude memory 백업 (새 컴퓨터엔 없음)
- 사용자: Pyomo/WaterTAP 입문, 한국어 설명 선호, `Study/`에 주석 단 사본으로 공부. 최종 목표는 PFAS 처리 공정 모델 묶음 (분리: GAC/IX/막 → PFAS 행방 추적(spent media, regen, 농축수). 분해: 전기화학/플라즈마/광촉매 → 단순 제거가 아니라 탈불소/무기화를 모델링).
- 작업 규칙: 코드는 사용자가 직접 짠다 (Claude는 가이드/리뷰/설명만, 사용자 파일 수정 금지). 줄 번호 답하기 전에 파일을 새로 읽는다. 커밋/푸쉬는 요청할 때만. EPA 가격은 전부 USD_2021 (확정, 다시 묻지 않기).
