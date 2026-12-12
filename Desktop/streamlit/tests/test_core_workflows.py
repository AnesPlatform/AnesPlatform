from services.auth_service import UserContext
from services.mentor_service import MentorService
from services.plan_service import PlanService
from services.session_service import SessionService
from services.scheduling_service import SchedulingService
from services.indicator_service import IndicatorService
from database.in_memory import InMemoryRepository


def test_transfer_accept_updates_primary_assignment_and_patient():
    repo=InMemoryRepository({
        "Patients":[{"Patient_ID":"P1","Primary_Mentor_ID":"M1","Primary_Mentor_Assignment_ID":"A1"}],
        "إسناد المرشد":[
            {"Mentor_Assignment_ID":"A1","Patient_ID":"P1","Mentor_ID":"M1","Is_Primary":True,"Status":"نشط"},
            {"Mentor_Assignment_ID":"A2","Patient_ID":"P1","Mentor_ID":"M2","Is_Primary":False,"Status":"قيد الانتظار"},
        ]
    })
    service=MentorService(repo)
    user=UserContext(email="m2@example.com",role="User",mentor_id="M2")
    service.accept_transfer("A2",user)
    assert repo.get("إسناد المرشد","A1")["Status"]=="منتهي"
    assert repo.get("إسناد المرشد","A2")["Is_Primary"] is True
    assert repo.get("Patients","P1")["Primary_Mentor_ID"]=="M2"
    assert repo.get("Patients","P1")["Primary_Mentor_Assignment_ID"]=="A2"


def test_delegated_session_keeps_original_mentor_and_sets_delegate():
    repo=InMemoryRepository({
        "إسناد الخطط":[{"Assignment_ID":"PA1","Patient_ID":"P1","Plan_ID":"PL1","Status":"IN Progress"}],
        "جلسات الخطط":[{"Session_ID":"PL1-S01","Plan_Code":"PL1","Session_No":1}],
        "سجل جلسات الدعم":[],
    })
    service=SessionService(repo)
    sid=service.delegate_session("P1","PA1","PL1-S01","M1","M2","m1@example.com","سبب")
    row=repo.get("سجل جلسات الدعم",sid)
    assert row["Mentor_ID"]=="M1"
    assert row["Original_Mentor_ID"]=="M1"
    assert row["Delegated_To_Mentor_ID"]=="M2"
    assert row["Delegation_Status"]=="محالة"
    assert row["Session_Status"]=="محالة - بانتظار تحديد الموعد"


def test_indicator_scoring_and_dual_rule():
    questions=[]
    answers=[]
    # one question per indicator is enough for this isolated logic test
    for i,code in enumerate(["IND-01","IND-02","IND-03","IND-04"],1):
        questions.append({"Indicator_Code":code,"Question_Code":f"Q{i}","رقم السؤال":1})
    repo=InMemoryRepository({
        "أسئلة المؤشرات":questions,
        "إجابات المؤشرات":[],
        "نتائج المؤشرات":[],
        "الخطط المقترحه":[],
        "سجل الإجابات":[{"Assessment_ID":"AS1","Patient_ID":"P1"}],
    })
    s=IndicatorService(repo)
    s.save_answer("AS1","IND-01","Q1",5)
    s.save_answer("AS1","IND-02","Q2",1)
    s.save_answer("AS1","IND-03","Q3",1)
    s.save_answer("AS1","IND-04","Q4",5)
    result=s.calculate("AS1")
    # IND-01 and IND-03 are clear needs => dual
    assert result["Rule_ID"]=="RULE-DUAL"
    assert result["Plan_ID"]=="PLM"


def test_indicator_select_one_indicator_at_a_time():
    questions=[]
    for code in ["IND-01","IND-02","IND-03","IND-04"]:
        for n in (1,2):
            questions.append({"Indicator_Code":code,"Question_Code":f"{code}-Q{n}","رقم السؤال":n})
    repo=InMemoryRepository({
        "أسئلة المؤشرات":questions,"إجابات المؤشرات":[],"نتائج المؤشرات":[],"الخطط المقترحه":[],
        "سجل الإجابات":[],"تعريف المؤشرات":[],
    })
    s=IndicatorService(repo)
    aid=s.start_assessment("P1","قبلي","M1")
    assert [str(r["Assessment_ID"]) for r in s.open_assessments("P1")]==[aid]
    # حفظ مؤشر واحد فقط لا يكمل القياس
    s.save_indicator_answers(aid,"IND-01",{"IND-01-Q1":5,"IND-01-Q2":4})
    assert s.progress(aid)["IND-01"]==(2,2)
    assert s.progress(aid)["IND-02"]==(0,2)
    assert not s.is_complete(aid)
    # إجابات ناقصة للمؤشر مرفوضة
    import pytest
    from core.errors import ValidationError
    with pytest.raises(ValidationError):
        s.save_indicator_answers(aid,"IND-02",{"IND-02-Q1":1})
    s.save_indicator_answers(aid,"IND-02",{"IND-02-Q1":1,"IND-02-Q2":2})   # مستقر
    for code in ["IND-03","IND-04"]:
        s.save_indicator_answers(aid,code,{f"{code}-Q1":4,f"{code}-Q2":4})   # مستقر
    assert s.is_complete(aid)
    result=s.calculate(aid)
    assert result["Plan_ID"]=="PL1"   # IND-01 احتياج واضح فقط
    assert s.open_assessments("P1")==[]


def test_every_schema_column_has_arabic_label():
    import json, re
    from pathlib import Path
    from ui.labels import col, sheet
    schema=json.loads((Path(__file__).resolve().parents[1]/"data"/"schema_snapshot.json").read_text())
    for sheet_name, spec in schema.items():
        assert not re.search(r"[A-Za-z]{3,}", sheet(sheet_name).replace("PL5","")), sheet_name
        for h in spec["headers"]:
            assert not re.search(r"[A-Za-z]{3,}", col(h)), h
