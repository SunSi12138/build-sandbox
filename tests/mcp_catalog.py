"""End-to-end MCP contract checks, only called inside ApiSmoke's disposable installation."""
import base64
import hashlib
import io
import zipfile


def exercise_catalog(call, tools, readonly, jpeg):
    seen = set()
    visible = {tool["name"] for tool in readonly}
    assert visible == {name for name, tool in tools.items() if tool["annotations"]["readOnlyHint"]}
    def check_parameters(schema):
        for name, field in schema.get("properties", {}).items():
            assert field.get("description") and field["description"] != name, name
            check_parameters(field)
        if isinstance(schema.get("items"), dict):
            check_parameters(schema["items"])

    for tool in tools.values():
        schema = tool["inputSchema"]
        check_parameters(schema)
        assert schema["additionalProperties"] is False and tool["description"]
        for field in ("body", "query"):
            if field in schema["properties"]:
                assert schema["properties"][field]["additionalProperties"] is False, tool["name"]

    def run(name, /, **args):
        response = call(name, args)
        seen.add(name)
        return response.get("structuredContent", response["content"])

    def reject(name, /, **args):
        call(name, args, error=True)

    def remove(kind, key):
        run("delete_" + kind, id=key, confirm=True)

    def ids(rows):
        return {row["id"] for row in rows}

    def binary(file):
        return next(c["resource"] for c in file if c["type"] == "resource")["blob"]

    def encoded(data):
        return base64.b64encode(data).decode()

    def photo(phase):
        return run("upload_photo", phase=phase, base64=encoded(jpeg))["id"]

    boot = run("get_bootstrap")
    today = boot["today"]
    run("get_dashboard")
    run("list_backups")
    settings = run("get_settings")
    assert run("update_settings", body=settings)["streetName"] == settings["streetName"]
    for kind, plural in (("community", "communities"), ("point_type", "point_types"),
                         ("issue_type", "issue_types"), ("activity_type", "activity_types"),
                         ("remediation_type", "remediation_types"), ("tag", "tags")):
        body = {"name": "工具验收" + kind}
        if kind == "community":
            body["title"] = "验收社区"
        key = run("create_" + kind, body=body)["id"]
        run("update_" + kind, id=key, body={**body, "name": body["name"] + "二"})
        assert key in ids(run("list_" + plural)["items"])
        remove(kind, key)
    tag = run("create_tag", body={"name": "综合验收"})["id"]
    community = boot["communities"][0]["id"]
    point = dict(name="工具验收点位", address="示范路", communityId=community, typeId=boot["pointTypes"][0]["id"])
    p = run("create_point", body=point)["id"]
    q = run("create_point", body={**point, "name": "第二点位", "temporary": True})["id"]
    assert not run("promote_point", id=q, body={"frequency": "weekly"})["temporary"]
    run("update_point", id=p, body={**point, "contact": "测试"})
    assert run("set_point_status", id=p, body={"disabled": True})["disabled"]
    run("set_point_status", id=p, body={"disabled": False})
    assert p in ids(run("list_points", query={"q": point["name"]})["items"])
    run("batch_update_tags", body=dict(ids=[p, q], kind="point", operation="add", tagIds=[tag]))
    reject("batch_update_tags", body=dict(ids=[p, "missing"], kind="point", operation="replace", tagIds=[]))
    assert tag in ids(run("get_point", id=p)["point"]["tags"])
    run("batch_update_tags", body=dict(ids=[p, q], kind="point", operation="remove", tagIds=[tag]))
    cover = photo("point")
    run("upload_photo_thumbnail", id=cover, base64=encoded(jpeg))
    assert run("read_photo", id=cover)[0]["type"] == "image"
    run("attach_point_photos", id=p, body={"photoIds": [cover]})
    remove("photo", photo("point"))
    attachment = run("upload_attachment", pointId=p, name="验收.txt", base64=encoded(b"ok"))["id"]
    run("update_attachment", id=attachment, body={"name": "文件.txt", "notes": "修订"})
    assert run("get_attachment", id=attachment)["name"] == "文件.txt"
    assert attachment in ids(run("list_point_attachments", id=p)["items"])
    assert binary(run("read_attachment", id=attachment)) == encoded(b"ok")
    remove("attachment", attachment)
    exercise_transfers(run, reject, p, jpeg)

    day = {"from": today, "to": today}
    activity = dict(name="工具验收活动", typeId=next(t["id"] for t in boot["activityTypes"] if t["template"] == "general"),
                    pointId=p, date=today, content="宣讲")
    act = run("create_activity", body={**activity, "photoIds": [photo("activity")]})["activity"]["id"]
    assert len(run("update_activity", id=act, body=activity)["photos"]) == 1
    run("reassign_activity_point", id=act, body={"pointId": q})
    assert run("get_activity", id=act)["activity"]["pointId"] == q
    assert act in ids(run("list_activities", query={"pointId": q})["items"])
    site = photo("site")
    problem = dict(issueTypeId=boot["issueTypes"][0]["id"], description="验收问题", requirement="清运",
                   deadline=today, responsibleUnit="测试单位")
    normal = dict(date=today, inspector="测试人", result="normal", pointId=p)
    detail = run("create_inspection", body={**normal, "pointId": q, "result": "issues",
                                           "issues": [{**problem, "photoIds": [site]}]})
    visit = detail["inspection"]["id"]
    issue = detail["issues"][0]["id"]
    run("update_inspection", id=visit, body=dict(date=today, inspector="经办人"))
    reject("set_inspection_relations", id=visit, body={"pointIds": [p]})
    reject("set_point_relations", id=p, body={"inspectionIds": [visit]})
    reject("set_activity_relations", id=act, body={"tagId": tag})
    reject("set_inspection_relations", id=visit, body={})
    reject("list_issues", query={"pointIds": [p]})
    assert run("get_inspection", id=visit)["inspection"]["pointId"] == q
    run("reassign_inspection_point", id=visit, body={"pointId": p})
    run("update_issue", id=issue, body=problem)
    assert issue in ids(run("list_issues", query={"pointId": p})["items"])
    assert visit in ids(run("list_inspections", query={"pointId": p})["items"])
    run("count_inspections", query={"pointId": p})
    form = dict(title="工具验收事项", receivedDate=today, source="public", content="记录", handler="经办人")
    links = dict(tagIds=[tag], pointIds=[p, q], inspectionIds=[visit], activityIds=[act])
    reject("create_matter", body={**form, **links, "activityIds": ["missing"]})
    assert run("list_matters", query={"q": form["title"]})["total"] == 0
    m = run("create_matter", body={**form, **links})["id"]
    record = run("get_matter", id=m)
    assert ids(record["matter"]["points"]) == {p, q} and ids(record["matter"]["tags"]) == {tag}
    assert ids(record["inspections"]) == {visit} and ids(record["activities"]) == {act}
    reject("update_matter", id=m, body={**form, "title": "应回滚", "pointIds": [], "activityIds": ["missing"]})
    assert run("get_matter", id=m)["matter"]["title"] == form["title"]
    assert not run("update_matter", id=m, body={**form, "pointIds": []})["points"]
    run("set_matter_relations", id=m, body=links)
    reject("set_matter_relations", id=m, body={"matterIds": [m]})
    for kind, key in (("point", p), ("activity", act), ("inspection", visit), ("issue", issue)):
        run("set_" + kind + "_relations", id=key, body={"matterIds": [m]})
    run("record_matter_action", id=m, body=dict(kind="note", date=today, notes="跟进"))
    assert run("get_work_report", query={**day, "pointId": p})["matters"] == 1

    def pair(key):
        return {"photoIds": [key], "photoPairs": [{"photoId": key, "sitePhotoId": site}]}

    after, extra, review = photo("after"), photo("after"), photo("review")
    reject("record_feedback", id=issue, body=dict(date=today, notes="拼写错误", photoPairs=[{"badId": after}]))
    feedback = run("record_feedback", id=issue, body={**pair(after), "date": today, "notes": "清理", "photoIds": [extra, after]})
    run("update_issue_action", id=issue, actionId=feedback["actions"][0]["id"], body=dict(date=today, notes="修订"))
    run("review_issue", id=issue, body=dict(date=today, conclusion="通过", **pair(review)))
    history = run("get_point_history", query={"pointId": p, **day})
    assert history["total"] == 1
    photos = {f["id"]: f.get("sitePhotoId") for a in history["items"][0]["actions"] for f in a["photos"]}
    assert photos == {after: site, review: site, extra: None}
    run("return_issue", id=issue, body={"reason": "再次核实"})
    for name, info in (("record_inspection_feedback_batch", dict(notes="第二次整改", **pair(photo("after")))),
                       ("review_inspection_batch", dict(conclusion="通过", **pair(photo("review"))))):
        run(name, id=visit, body={"date": today, "items": [dict(issueId=issue, **info)]})
    assert run("get_issue", id=issue)["issue"]["status"] == "closed"
    for kind, key in (("inspection_record", visit), ("inspection_notice", visit),
                      ("rectification_record", visit), ("activity_record", act)):
        assert binary(run("export_" + kind, id=key))
    for kind in ("inspection", "activity", "remediation", "rectification"):
        assert binary(run("export_" + kind + "_ledger", **day))
    run("return_issue", id=issue, body={"reason": "跟进"})
    follow = dict(issueId=issue, kind="feedback", notes="已完成")
    reject("create_inspection", body={**normal, "pointId": q, "previousActions": [follow]})
    reject("create_inspection", body={**normal, "previousActions": [{**follow, "photoIds": ["missing"]}]})
    assert run("list_inspections", query={"pointId": p})["total"] == 1
    assert run("get_issue", id=issue)["issue"]["status"] == "pending"
    for kind, status in (("pending", "pending"), ("feedback", "feedback"), ("return", "pending"),
                         ("feedback", "feedback"), ("review", "closed")):
        saved = run("create_inspection", body={**normal, "previousActions": [{**follow, "kind": kind}]})["inspection"]
        assert run("get_issue", id=issue)["issue"]["status"] == status
        if kind == "pending":
            assert problem["description"] in saved["notes"]
        remove("inspection", saved["id"])
    remove("inspection", visit)
    remove("activity", act)
    remove("matter", m)
    remove("tag", tag)
    run("delete_points_batch", ids=[p], confirm=True)
    remove("point", q)
    assert seen == set(tools), sorted(set(tools) ^ seen)
    print(f"PASS MCP catalog: {len(seen)} tools, {len(visible)} read-only", flush=True)


def exercise_transfers(run, reject, point, jpeg):
    data = b"mcp-file" * (800 * 1024)
    digest = hashlib.sha256(data).hexdigest()
    step = 1024 * 1024
    def upload(content, **metadata):
        key = None
        for offset in range(0, len(content), step):
            header = {"transferId": key} if key else metadata
            part = dict(offset=offset, size=len(content), base64=base64.b64encode(content[offset:offset + step]).decode(), **header)
            result = run("upload_file_chunk", body=part)
            key = result["transferId"]
            if offset == 0:
                reject("upload_file_chunk", body=dict(offset=2, size=len(content), base64="YQ==", transferId=key))
        assert result["done"]
        return result

    def download(info):
        recovered = bytearray()
        while True:
            block = run("read_file_chunk", query={"transferId": info["transferId"], "offset": len(recovered), "length": step})
            recovered.extend(base64.b64decode(block["base64"], validate=True))
            assert len(recovered) == block["nextOffset"]
            if block["done"]:
                break
        assert info["size"] == len(recovered) and info["sha256"] == hashlib.sha256(recovered).hexdigest()
        return recovered

    attachment = upload(data, name="大附件.txt", pointId=point, sha256=digest)["attachment"]["id"]
    assert download(run("read_attachment", id=attachment)) == data
    run("delete_attachment", id=attachment, confirm=True)
    # A valid small image with large JPEG comment segments exercises the real Word media writer.
    large = jpeg[:2] + (b"\xff\xfe\xff\xff" + b"A" * 65533) * 98 + jpeg[2:]
    photo = upload(large, phase="site")["photo"]["id"]
    assert download(run("read_photo", id=photo, thumbnail=False)) == large
    form = dict(date=run("get_bootstrap")["today"], inspector="验收员", pointId=point, result="normal", photoIds=[photo])
    visit = run("create_inspection", body=form)["inspection"]["id"]
    document = download(run("export_inspection_record", id=visit))
    with zipfile.ZipFile(io.BytesIO(document)) as package:
        assert package.testzip() is None and "word/document.xml" in package.namelist()
    run("delete_inspection", id=visit, confirm=True)
    part = dict(offset=0, size=len(jpeg), base64=base64.b64encode(jpeg).decode(), phase="site")
    reject("upload_file_chunk", body={**part, "sha256": "0" * 64})
    uploaded = run("upload_file_chunk", body=part)
    run("delete_photo", id=uploaded["photo"]["id"], confirm=True)
