"""渡り配線の求解、検算、診断、入出力を確かめる。"""

import json
import random
from dataclasses import asdict, replace
from itertools import product

import pytest

from src.build_data import make_devices
from src.diagnose import RELAX, cause_of, diagnose
from src.report import current_rule, main
from src.solver import (
    ROOT,
    Device,
    Settings,
    audit,
    build_arcs,
    build_model,
    read_data,
    solve,
)

BASE = Settings(**json.loads((ROOT / "settings.json").read_text(encoding="utf-8")))
# 問題文の小例。制御盤 (0, 0)、1口16A、機器3台が一列に並ぶ。
SMALL = replace(BASE, cabinet_x_m=0, cabinet_y_m=0, cabinet_ports=2, max_drop_v=4.0)
LINE = [
    Device("P", "入出力ユニット", 4, 0, 8.0, 2),
    Device("Q", "入出力ユニット", 7, 0, 5.0, 2),
    Device("R", "カメラ", 9, 0, 4.0, 0),
]


def enumerate_best(devices, settings):
    """全部のつなぎ方を調べ、上限を守る最小費用を返す。なければ None。"""
    best = None
    n = len(devices)
    for choice in product(range(n + 1), repeat=n):
        parent = dict(enumerate(choice, 1))
        try:
            checked = audit(devices, settings, parent)
        except ValueError:
            continue
        if not checked["problems"] and (best is None or checked["cost_kyen"] < best):
            best = checked["cost_kyen"]
    return best


def test_small_case_by_hand():
    """小例の最適値が手計算と一致する。"""
    # 全部を1系統にすると36千円だが17Aで上限を超える。P単独とQ→Rなら
    # 14 + 20 + 10 = 44千円、P→QとR単独なら 14 + 12 + 24 = 50千円。
    found = solve(LINE, SMALL)
    assert found.status == "最適"
    assert found.cost_kyen == enumerate_best(LINE, SMALL) == 44
    assert found.parent == {1: 0, 2: 0, 3: 2}


def test_current_limit_boundary():
    """電流が上限ちょうどなら1系統にでき、0.1A低いとできない。"""
    one = replace(SMALL, cabinet_ports=1, max_drop_v=9.0)
    assert solve(LINE, replace(one, max_current_a=17.0)).status == "最適"
    assert solve(LINE, replace(one, max_current_a=16.9)).status == "実行不能"


@pytest.mark.parametrize("seed", range(30))
def test_against_enumeration(seed):
    """機器5台の乱数例で、係数の大小によらず全列挙と一致する。"""
    rng = random.Random(seed)
    devices = make_devices(5, seed)
    settings = replace(
        BASE,
        cabinet_ports=rng.randint(1, 4),
        max_current_a=rng.choice([6, 8, 12]),
        max_drop_v=rng.choice([1.0, 1.5, 2.5]),
    )
    best = enumerate_best(devices, settings)
    for tight in (True, False):
        found = solve(devices, settings, tight=tight)
        assert found.status == ("実行不能" if best is None else "最適")
        assert found.cost_kyen == best


def test_base_plan_satisfies_audit():
    """基本条件の提案が検算に合格し、現行ルールより高くない。"""
    devices, settings = read_data()
    found = solve(devices, settings)
    checked = audit(devices, settings, found.parent)
    assert found.status == "最適"
    assert checked["problems"] == [] and checked["missing"] == []
    assert checked["cost_kyen"] == found.cost_kyen


def test_tight_bound_is_valid():
    """係数を小さくしても最適値は変わらず、線形緩和の下界は下がらない。"""
    devices, settings = make_devices(12, 3), BASE
    values = []
    for tight in (True, False):
        model, *_ = build_model(devices, settings, tight=tight, linear=True)
        model.optimize()
        values.append(model.ObjVal)
    best = solve(devices, settings).cost_kyen
    assert values[1] - 1e-6 <= values[0] <= best + 1e-6
    assert solve(devices, settings, tight=False).cost_kyen == best


def test_leaf_devices_never_feed_others():
    """渡り出力のない機器から出る候補を作らない。"""
    devices = make_devices(15, 1)
    assert all(a.tail == 0 or devices[a.tail - 1].out_ports for a in build_arcs(devices, BASE))


@pytest.mark.parametrize("seed", [11, 12, 13, 14])
def test_relaxation_is_minimal(seed):
    """緩和した値なら配線でき、1単位小さいと配線できない。"""
    devices = make_devices(8, seed)
    settings = replace(BASE, cabinet_ports=1, max_drop_v=1.2, max_current_a=16)
    assert solve(devices, settings).status == "実行不能"
    found = diagnose(devices, settings)
    for name, (field, step, _) in RELAX.items():
        value = found.need[name].value
        if value is None:
            assert found.need[name].status == "不可"
            continue
        assert found.need[name].status == "最小"
        assert solve(devices, replace(settings, **{field: value})).status == "最適"
        less = replace(settings, **{field: round(value - step, 1)})
        assert solve(devices, less).status == "実行不能"
    kept = [d for d in devices if d.id not in found.deferred]
    assert found.proven and found.deferred and solve(kept, settings).status == "最適"


def test_unproven_relaxation_is_marked():
    """判定の時間がなければ、「最小」や「不可」とは答えない。"""
    devices = make_devices(8, 11)
    settings = replace(BASE, cabinet_ports=1, max_drop_v=1.2)
    found = diagnose(devices, settings, budget_s=0)
    assert {n.status for n in found.need.values()} == {"未確定"}
    assert not found.proven
    assert "時間内に分かりませんでした" in found.message()


def test_minimum_deferral():
    """見送る機器の数が、部分集合の全列挙と一致する。"""
    devices = make_devices(6, 5)
    settings = replace(BASE, cabinet_ports=1, max_drop_v=1.5)
    most = 0
    for keep in product([False, True], repeat=6):
        kept = [d for d, k in zip(devices, keep, strict=True) if k]
        if len(kept) > most and solve(kept, settings).status == "最適":
            most = len(kept)
    assert 6 - len(diagnose(devices, settings).deferred) == most < 6


def test_causes():
    """単独、合計、組合せの原因を区別する。"""
    heavy = replace(SMALL, max_current_a=6)
    assert cause_of(LINE, heavy) == ("単独でも上限を超える機器がある", ("P",))
    assert cause_of(LINE, replace(SMALL, cabinet_ports=1))[0] == "電流の合計が供給能力を超える"
    # 合計30Aは2口で足りるが、10A3台は2系統に分けられない。
    three = [replace(d, current_a=10.0) for d in LINE]
    assert cause_of(three, SMALL)[0] == "機器の組合せ"
    assert solve(three, SMALL).status == "実行不能"


def test_timeout_is_not_infeasible():
    """制限時間0秒で打ち切っても、実行不能とは答えない。"""
    devices, settings = read_data()
    assert solve(devices, settings, time_limit_s=0).status == "打切り"


def test_audit_finds_violations():
    """上限違反と閉路を検算で見つける。"""
    checked = audit(LINE, replace(SMALL, max_drop_v=0.5), {1: 0, 2: 1, 3: 2})
    assert "Pの手前の電流" in checked["problems"]
    assert "Rの電圧降下" in checked["problems"]
    assert "Rの渡り出力" in audit(LINE, SMALL, {1: 3, 2: 0, 3: 0})["problems"]
    with pytest.raises(ValueError, match="つながっていません"):
        audit(LINE, SMALL, {1: 2, 2: 1, 3: 0})


def test_current_rule_respects_limits():
    """現行ルールも、つないだ範囲では上限を守る。"""
    for seed in range(5):
        devices = make_devices(15, seed)
        assert not audit(devices, BASE, current_rule(devices, BASE))["problems"]


def write(folder, devices, settings):
    """入力ファイルを作る。"""
    lines = [",".join(Device.__dataclass_fields__)]
    lines += [",".join(map(str, asdict(d).values())) for d in devices]
    (folder / "devices.csv").write_text("\n".join(lines), encoding="utf-8")
    (folder / "settings.json").write_text(json.dumps(asdict(settings)), encoding="utf-8")


def test_old_output_is_removed(tmp_path):
    """実行不能になったら、前回の案を残さない。"""
    write(tmp_path, LINE, SMALL)
    assert main(tmp_path).startswith("最適")
    assert (tmp_path / "output/plans.csv").exists()
    write(tmp_path, LINE, replace(SMALL, cabinet_ports=1))
    assert "制御盤の出力口を2口にする" in main(tmp_path)
    assert not (tmp_path / "output/plans.csv").exists()


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "Q"},
        {"current_a": 0.0},
        {"current_a": float("nan")},
        {"out_ports": -1},
        {"y_m": 10},
        {"x_m": ""},
    ],
)
def test_bad_devices_are_rejected(tmp_path, bad):
    """重複、範囲外、欠損を拒む。"""
    write(tmp_path, [replace(LINE[0], **bad), *LINE[1:]], SMALL)
    with pytest.raises(ValueError):
        read_data(tmp_path)


def test_bad_settings_are_rejected(tmp_path):
    """負の値と、項目の不足を拒む。"""
    write(tmp_path, LINE, replace(SMALL, max_drop_v=-1))
    with pytest.raises(ValueError):
        read_data(tmp_path)
    (tmp_path / "settings.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="項目"):
        read_data(tmp_path)
