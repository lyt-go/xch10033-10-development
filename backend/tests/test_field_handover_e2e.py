"""端到端验证：点位移交临时接管 + 瓶签幂等提交 + 样品流转回执校验。

运行方式（需要先启动干净的后端实例）：
    cd backend
    rm -f runtime/workbench.sqlite3
    .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 &
    python3 -I tests/test_field_handover_e2e.py

覆盖要点：
- 授权按「地块+点位」双键锁定，相邻地块同名点位不能绕过权限；
- 同一瓶签重投幂等，不产生第二条提交/接收记录，采样人与时间不被改写；
- 交还需领取巡查表，交还后原测组凭旧号补交、借调组授权结束；
- 样品流转凭回执和原瓶签校验，区分借调期提交与交还后录入。
"""
import json
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8000/api"
PASS = 0
FAIL = 0


def call(method, path, body=None):
    if "?" in path:
        base, query = path.split("?", 1)
        path = base + "?" + urllib.parse.urlencode(
            urllib.parse.parse_qsl(query)
        )
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode())


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} :: {detail}")


def create(module, values):
    return call("POST", f"/{module}", {"values": values})


def action(module, entry_id, act, values=None):
    return call("POST", f"/{module}/{entry_id}/actions", {"action": act, "values": values})


# 1. 借调甲组在授权点位 SAMP-001-B（PLOT-001）提交瓶签 —— 应为借调期提交
print("【场景1】借调组在批准的地块+点位提交瓶签")
st, r = create("bottle_submission", {
    "瓶签号": "BT-E2E-001", "关联地块": "PLOT-001", "采样点位": "SAMP-001-B",
    "提交测组": "外业甲组", "实际采样人": "借调-刘采样", "采样时间": "2026-12-06 10:20",
})
check("提交成功", st == 200 and r["ok"], r)
check("标记为借调期提交", r.get("entry", {}).get("提交来源") == "借调期提交", r)
check("自动关联回执", r.get("entry", {}).get("关联回执") == "HAND-2026-001", r)
check("固化实际采样人", r.get("entry", {}).get("实际采样人") == "借调-刘采样", r)

# 2. 借调组换到相邻地块 PLOT-002 的同名点位 SAMP-001-B —— 必须拒绝
print("【场景2】相邻地块同名点位不能绕过授权")
st, r = create("bottle_submission", {
    "瓶签号": "BT-E2E-002", "关联地块": "PLOT-002", "采样点位": "SAMP-001-B",
    "提交测组": "外业甲组", "实际采样人": "借调-刘采样", "采样时间": "2026-12-06 11:00",
})
check("跨地块同名点位被拒", not r["ok"] and "授权" in r["message"], r)

# 3. 同一瓶签补传（重投原请求）—— 不产生第二条记录
print("【场景3】同一瓶签重投幂等，不产生第二条接收/提交记录")
st, before = call("GET", "/bottle_submission?size=200")
n_before = before["total"]
st, r = call("POST", "/field-work/bottle-submissions", {"values": {
    "瓶签号": "BT-E2E-001", "关联地块": "PLOT-001", "采样点位": "SAMP-001-B",
    "提交测组": "外业甲组", "实际采样人": "借调-刘采样-篡改", "采样时间": "2026-12-06 10:20",
}})
st, after = call("GET", "/bottle_submission?size=200")
check("重投返回成功且合并", r["ok"], r)
check("记录总数不变", after["total"] == n_before, (n_before, after["total"]))
merged = next(x for x in after["items"] if x["瓶签号"] == "BT-E2E-001")
check("采样人未被重投覆盖", merged["实际采样人"] == "借调-刘采样", merged)
check("仍是待受理（未产生接收记录）", merged["status"] == "待受理", merged)

# 4. 原测组在授权生效期间提交 —— 拒绝
print("【场景4】交接期间原测组不能在授权生效时提交")
st, r = create("bottle_submission", {
    "瓶签号": "BT-E2E-003", "关联地块": "PLOT-001", "采样点位": "SAMP-001-B",
    "提交测组": "外业一组", "实际采样人": "原组-赵采样", "采样时间": "2026-12-06 12:00",
})
check("原组生效期提交被拒", not r["ok"] and "交还" in r["message"], r)

# 5. 交还回执全生命周期：缺巡查表编号拒绝，动作载荷领取巡查表后成功
print("【场景5】借调组结束权限，原组在交还窗口领巡查表并交还")
st, r = create("point_handover", {
    "回执编号": "HAND-E2E-010", "关联地块": "PLOT-001", "点位编号": "SAMP-001-A",
    "原测组": "外业一组", "借调测组": "外业丙组", "授权班次": "2026-12-06中班",
})
check("新回执登记成功", r["ok"], r)
rid = r["entry"]["id"]
st, r = action("point_handover", rid, "授权接管")
check("授权接管生效", r["ok"] and r["entry"]["status"] == "生效中", r)
st, r = action("point_handover", rid, "交还点位")
check("无巡查表拦截交还", not r["ok"] and "巡查表" in r["message"], r)
st, r = action("point_handover", rid, "交还点位", {"巡查表编号": "PATROL-E2E-1"})
check("领取巡查表后交还成功", r["ok"] and r["entry"]["status"] == "已交还", r)
check("巡查表编号已登记", r["entry"]["巡查表编号"] == "PATROL-E2E-1", r)
st, r = action("point_handover", rid, "交还点位")
check("已交还不能重复交还", not r["ok"], r)

# 把种子回执1也走完交还流程，验证借调组结束权限后旧瓶签的处理
st, r = action("point_handover", 1, "交还点位", {"巡查表编号": "PATROL-0101"})
check("HAND-2026-001 交还完成", r["ok"] and r["entry"]["status"] == "已交还", r)
# 交还后借调人用原请求重投已提交的瓶签 —— 幂等合并，资格已变为交还后
st, r = call("POST", "/field-work/bottle-submissions", {"values": {
    "瓶签号": "BT-E2E-001", "关联地块": "PLOT-001", "采样点位": "SAMP-001-B",
    "提交测组": "外业甲组", "实际采样人": "借调-刘采样", "采样时间": "2026-12-06 10:20",
}})
check("交还后借调人重投旧号仍幂等合并", r["ok"] and r["entry"]["实际采样人"] == "借调-刘采样", r)

# 6. 交还后原组用原号继续补交（HAND-2026-002 已交还，点位 SAMP-002-A）
print("【场景6】交还后原测组返回原地块页面用原号补交")
st, r = create("bottle_submission", {
    "瓶签号": "BT-E2E-100", "关联地块": "PLOT-002", "采样点位": "SAMP-002-A",
    "提交测组": "外业二组", "实际采样人": "原组-王采样", "采样时间": "2026-12-06 14:00",
})
check("交还后原组补交成功", r["ok"], r)
check("标记交还后录入", r.get("entry", {}).get("提交来源") == "交还后录入", r)
check("关联原回执", r.get("entry", {}).get("关联回执") == "HAND-2026-002", r)

# 7. 借调人交还后用原请求重投旧瓶签（种子 BT-2026-0001 待受理，回执1仍生效中→先模拟交还）
print("【场景7】旧号追溯：从旧号找到尚未受理的提交与当前资格")
st, r = call("GET", "/field-work/bottles/BT-2026-0001/trace?team=外业一组")
check("能凭旧号找到待受理提交", r["found"] and r["submission"]["status"] == "待受理", r)
check("追溯返回资格信息", "eligibility" in r and "can_submit" in r["eligibility"], r)
check("旧提交采样人保持借调人", r["submission"]["实际采样人"] == "借调-刘采样", r)

# 8. 受理回包幂等：种子 BT-2026-0001 受理一次，重复受理拒绝
print("【场景8】收样回包：同一瓶签只有一条接收记录")
target = next(x for x in call("GET", "/bottle_submission?size=200")[1]["items"]
              if x["瓶签号"] == "BT-2026-0001")
st, r = action("bottle_submission", target["id"], "受理回包")
check("首次受理成功", r["ok"] and r["entry"]["status"] == "已受理", r)
check("受理只补受理时间", bool(r["entry"]["受理时间"]), r)
check("采样人和时间不变", r["entry"]["实际采样人"] == "借调-刘采样"
      and r["entry"]["采样时间"] == "2026-12-06 10:20", r)
st, r = action("bottle_submission", target["id"], "受理回包")
check("重复受理被拒", not r["ok"] and "不能重复接收" in r["message"], r)
# 已受理瓶签再次提交也被拒
st, r = call("POST", "/field-work/bottle-submissions", {"values": {
    "瓶签号": "BT-2026-0001", "关联地块": "PLOT-001", "采样点位": "SAMP-001-B",
    "提交测组": "外业甲组", "实际采样人": "别人", "采样时间": "2026-12-06 15:00",
}})
check("已受理瓶签重投被拒", not r["ok"] and "第二条接收记录" in r["message"], r)

# 9. 样品流转页凭回执校验关联
print("【场景9】样品流转凭点位移交回执校验采样记录和原瓶签")
st, r = create("sample_dispatch", {
    "采样点位": "SAMP-001-B", "样品编号": "SP-E2E-0001", "样品类型": "表层土壤",
    "移交回执编号": "HAND-2026-001", "原瓶签号": "BT-2026-0001",
})
check("凭回执+原瓶签登记成功", r["ok"], r)
check("带入实际采样人（借调人留档）", r.get("entry", {}).get("实际采样人") == "借调-刘采样", r)
check("录入来源区分借调期", r.get("entry", {}).get("录入来源") == "借调期提交", r)

# 10. 错误/跨地块回执被拒
print("【场景10】回执范围校验")
st, r = create("sample_dispatch", {
    "采样点位": "SAMP-002-A", "样品编号": "SP-E2E-0002", "样品类型": "表层土壤",
    "移交回执编号": "HAND-2026-001",
})
check("回执不覆盖该点位被拒", not r["ok"] and "不覆盖" in r["message"], r)
st, r = create("sample_dispatch", {
    "采样点位": "SAMP-002-A", "样品编号": "SP-E2E-0003", "样品类型": "表层土壤",
    "移交回执编号": "NOT-EXIST",
})
check("不存在回执被拒", not r["ok"] and "不存在" in r["message"], r)

# 11. 已接收的另一瓶（BT-2026-0002）由原采样人留档，重复登记被拒
print("【场景11】已接收瓶签留档与防重复接收")
st, r = create("sample_dispatch", {
    "采样点位": "SAMP-002-A", "样品编号": "SP-E2E-0004", "样品类型": "表层土壤",
    "原瓶签号": "BT-2026-0002",
})
check("已受理瓶首次可建档", r["ok"], r)
st, r = create("sample_dispatch", {
    "采样点位": "SAMP-002-A", "样品编号": "SP-E2E-0005", "样品类型": "表层土壤",
    "原瓶签号": "BT-2026-0002",
})
check("同一已接收瓶不能二次登记接收", not r["ok"] and "不能重复登记接收" in r["message"], r)

# 12. 资格查询接口
print("【场景12】提交资格查询")
st, r = call("GET", "/field-work/eligibility?plot=PLOT-001&point=SAMP-001-A&team=外业一组")
check("交还后原组有补交资格(交还后录入)", r["can_submit"] is True and r["提交来源"] == "交还后录入", r)
st, r = call("GET", "/field-work/eligibility?plot=PLOT-001&point=SAMP-001-A&team=外业丙组")
check("交还后借调组授权已结束转常规", r["can_submit"] is True and r["提交来源"] == "常规录入", r)
st, r = call("GET", "/field-work/eligibility?plot=PLOT-002&point=SAMP-002-A&team=外业二组")
check("交还后原组有补交资格", r["can_submit"] is True and r["提交来源"] == "交还后录入", r)
st, r = call("GET", "/field-work/eligibility?plot=PLOT-002&point=SAMP-002-A&team=无关测组")
check("第三方测组不享交还后资格", r["can_submit"] is True and r["提交来源"] == "常规录入", r)
st, r = action("point_handover", 3, "授权接管")
check("HAND-2026-003 授权接管生效", r["ok"] and r["entry"]["status"] == "生效中", r)
st, r = call("GET", "/field-work/eligibility?plot=PLOT-003&point=SAMP-003-A&team=外业三组")
check("生效期原组无提交资格", r["can_submit"] is False and "接管" in r["message"], r)
st, r = call("GET", "/field-work/eligibility?plot=PLOT-003&point=SAMP-003-A&team=外业甲组")
check("生效期借调组有提交资格", r["can_submit"] is True and r["提交来源"] == "借调期提交", r)

# 13. 回执唯一性与并发授权互斥
print("【场景13】回执编号唯一、同点位授权互斥")
st, r = create("point_handover", {
    "回执编号": "HAND-2026-001", "关联地块": "PLOT-001", "点位编号": "SAMP-001-A",
    "原测组": "外业一组", "借调测组": "外业丁组", "授权班次": "X",
})
check("回执编号重复被拒", not r["ok"] and "已存在" in r["message"], r)
st, r = create("point_handover", {
    "回执编号": "HAND-E2E-011", "关联地块": "PLOT-003", "点位编号": "SAMP-003-A",
    "原测组": "外业三组", "借调测组": "外业丁组", "授权班次": "Y",
})
check("同点位进行中授权互斥", not r["ok"] and "进行中" in r["message"], r)

print(f"\n结果：通过 {PASS} 项，失败 {FAIL} 项")
raise SystemExit(1 if FAIL else 0)
