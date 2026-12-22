from test_review import version


def test_obligation_can_be_confirmed_and_replayed_with_version_checks(api, upload):
    task = upload(extra="付款期限由甲方决定，且应于2026年3月8日前支付。")
    path = "/tasks/" + task["id"]
    rows = api.get(path + "/obligations")
    assert rows.status_code == 200, rows.text
    item = next(row for row in rows.json() if row["domain"] == "payment")
    assert item["date_rule"]["kind"] == "explicit"
    assert item["due_date"] == "2026-03-08"

    body = version(task) | {
        "status": "confirmed",
        "due_date": "2026-03-08",
        "reminder_days": 5,
    }
    saved = api.put(path + "/obligations/" + item["id"], json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["status"] in {"confirmed", "overdue"}
    assert saved.json()["reminder_days"] == 5
    assert api.get(path + "/obligations").json()[0]["status"] in {
        "unconfirmed",
        "confirmed",
    }
    assert (
        api.put(
            path + "/obligations/" + item["id"],
            json=body | {"version": "00000000-0000-0000-0000-000000000000"},
        ).status_code
        == 409
    )
