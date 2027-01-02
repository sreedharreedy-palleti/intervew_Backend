from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List
from motor.motor_asyncio import AsyncIOMotorDatabase


def _to_date_str(val: Any) -> str:
    if not val:
        return ""
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d")
    s = str(val).strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    return ""


async def service_get_user_profile(current_user: dict, db: AsyncIOMotorDatabase) -> Dict[str, Any]:
    """
    Aggregates the candidate's real platform activity across courses, jobs,
    AI coding assignments, AI interviews, and resume ATS evaluations.
    """
    uid = str(current_user.get("_id", "")).strip()
    email = str(current_user.get("email") or "").strip().lower()
    name = current_user.get("name") or (email.split("@")[0] if email else "Candidate")

    # 1. Course enrollments & ATS scores
    course_apps: List[Dict[str, Any]] = []
    college = ""
    grad_year = ""
    skills_counts: Dict[str, int] = {}
    activity_dates: Dict[str, int] = {}

    def _bump_date(dt_val: Any):
        ds = _to_date_str(dt_val)
        if ds:
            activity_dates[ds] = activity_dates.get(ds, 0) + 1

    async for course in db["courses"].find():
        for st in course.get("enrolled_students", []):
            st_uid = str(st.get("user_id") or "").strip()
            st_email = str(st.get("email") or "").strip().lower()
            if (uid and st_uid == uid) or (email and st_email == email):
                if not college and st.get("college"):
                    college = st.get("college")
                if not grad_year and st.get("year"):
                    grad_year = str(st.get("year"))
                ats = st.get("ats_score")
                _bump_date(st.get("enrolled_at"))
                ai_an = st.get("ai_analysis") or {}
                for sk in (ai_an.get("matched_skills") or []):
                    sk_clean = str(sk).strip().title()
                    if sk_clean:
                        skills_counts[sk_clean] = skills_counts.get(sk_clean, 0) + 1
                course_apps.append({
                    "title": course.get("title", "Course"),
                    "ats_score": ats if ats is not None else 0,
                    "status": st.get("application_status", "pending"),
                    "date": _to_date_str(st.get("enrolled_at")),
                })

    # 2. Job applications
    job_apps: List[Dict[str, Any]] = []
    async for ja in db["job_applications"].find({"$or": [{"user_id": uid}, {"email": email}]}):
        if not college and ja.get("college"):
            college = ja.get("college")
        if not grad_year and ja.get("year"):
            grad_year = str(ja.get("year"))
        _bump_date(ja.get("applied_at"))
        ai_an = ja.get("ai_analysis") or {}
        for sk in (ai_an.get("matched_skills") or []):
            sk_clean = str(sk).strip().title()
            if sk_clean:
                skills_counts[sk_clean] = skills_counts.get(sk_clean, 0) + 1
        job_apps.append({
            "title": ja.get("job_title", "Job"),
            "company": ja.get("company_name", ""),
            "ats_score": ja.get("ats_score", 0),
            "status": ja.get("status", "pending"),
            "date": _to_date_str(ja.get("applied_at")),
        })

    # 3. Coding assignments & AI Interviews (case-insensitive email + courses fallback)
    import re
    email_regex = {"$regex": f"^\\s*{re.escape(email)}\\s*$", "$options": "i"} if email else None
    assign_query = {"$or": [{"user_id": uid}]}
    if email_regex:
        assign_query["$or"].append({"candidate_email": email_regex})

    assignments_list: List[Dict[str, Any]] = []
    assessment_graph: List[Dict[str, Any]] = []
    seen_assign_tokens = set()

    async for asg in db["assignments"].find(assign_query):
        tok = asg.get("assignment_token") or str(asg.get("_id"))
        seen_assign_tokens.add(tok)
        dt_str = _to_date_str(asg.get("submitted_at") or asg.get("terminated_at") or asg.get("started_at") or asg.get("created_at"))
        _bump_date(asg.get("submitted_at") or asg.get("started_at") or asg.get("created_at"))
        sc = asg.get("score")
        st = (asg.get("status") or "pending").lower()
        assignments_list.append({
            "course_title": asg.get("course_title", "Assessment"),
            "status": st,
            "score": sc,
        })
        if st in ("submitted", "completed", "terminated_violation") or sc is not None:
            assessment_graph.append({
                "type": "AI Assignment",
                "title": asg.get("course_title", "AI Assignment"),
                "score": round(float(sc if sc is not None else 0.0), 1),
                "date": dt_str,
            })

    # 4. AI Interviews
    interviews_list: List[Dict[str, Any]] = []
    seen_intv_tokens = set()
    async for intv in db["interviews"].find(assign_query):
        tok = intv.get("interview_token") or str(intv.get("_id"))
        seen_intv_tokens.add(tok)
        dt_str = _to_date_str(intv.get("completed_at") or intv.get("started_at") or intv.get("created_at"))
        _bump_date(intv.get("completed_at") or intv.get("started_at") or intv.get("created_at"))
        final_rep = intv.get("final_report") or {}
        sc = (
            intv.get("interview_score")
            if intv.get("interview_score") is not None
            else (intv.get("overall_score") if intv.get("overall_score") is not None else (
                final_rep.get("overall_score") if final_rep.get("overall_score") is not None else intv.get("score")
            ))
        )
        st = (intv.get("status") or "pending").lower()
        interviews_list.append({
            "course_title": intv.get("course_title", "AI Interview"),
            "status": st,
            "score": sc,
        })
        if st in ("completed", "submitted", "terminated_violation") or sc is not None:
            assessment_graph.append({
                "type": "AI Interview",
                "title": intv.get("course_title", "AI Interview"),
                "score": round(float(sc if sc is not None else 0.0), 1),
                "date": dt_str,
            })

    # 5. Also check enrolled_students records in courses for any assignment/interview scores not in top-level collections
    async for course in db["courses"].find():
        for st in course.get("enrolled_students", []):
            st_uid = str(st.get("user_id") or "").strip()
            st_email = str(st.get("email") or "").strip().lower()
            if (uid and st_uid == uid) or (email and st_email == email):
                a_tok = st.get("assignment_token")
                a_st = (st.get("assignment_status") or "").lower()
                a_sc = st.get("assignment_score")
                if a_tok and a_tok not in seen_assign_tokens and (a_st in ("submitted", "completed", "terminated_violation") or a_sc is not None):
                    seen_assign_tokens.add(a_tok)
                    assignments_list.append({"course_title": course.get("title", "AI Assignment"), "status": a_st or "submitted", "score": a_sc})
                    assessment_graph.append({
                        "type": "AI Assignment",
                        "title": course.get("title", "AI Assignment"),
                        "score": round(float(a_sc if a_sc is not None else 0.0), 1),
                        "date": _to_date_str(st.get("assignment_submitted_at") or st.get("enrolled_at")),
                    })
                i_tok = st.get("interview_token")
                i_st = (st.get("interview_status") or "").lower()
                i_sc = st.get("interview_score")
                if i_tok and i_tok not in seen_intv_tokens and (i_st in ("completed", "submitted", "terminated_violation") or i_sc is not None):
                    seen_intv_tokens.add(i_tok)
                    interviews_list.append({"course_title": course.get("title", "AI Interview"), "status": i_st or "completed", "score": i_sc})
                    assessment_graph.append({
                        "type": "AI Interview",
                        "title": course.get("title", "AI Interview"),
                        "score": round(float(i_sc if i_sc is not None else 0.0), 1),
                        "date": _to_date_str(st.get("interview_completed_at") or st.get("enrolled_at")),
                    })

    assessment_graph.sort(key=lambda x: x.get("date") or "")

    # Compute summary metrics
    all_ats = [a["ats_score"] for a in (course_apps + job_apps) if a.get("ats_score") is not None]
    avg_ats = round(sum(all_ats) / len(all_ats), 1) if all_ats else 0.0
    best_ats = max(all_ats) if all_ats else 0
    shortlisted_count = sum(1 for a in (course_apps + job_apps) if a.get("status") == "shortlisted")

    completed_exams = sum(1 for a in assignments_list if a.get("status") == "submitted")
    exam_scores = [float(a["score"]) for a in assignments_list if a.get("score") is not None]
    avg_exam_score = round(sum(exam_scores) / len(exam_scores), 1) if exam_scores else 0.0

    completed_interviews = sum(1 for i in interviews_list if i.get("status") == "completed")

    # Rank among total users
    total_candidates = await db["users"].count_documents({"role": {"$ne": "admin"}})

    # Earned platform badges
    badges = []
    if len(course_apps) + len(job_apps) >= 1:
        badges.append({"id": "applicant", "label": "Active Applicant", "tier": "primary"})
    if shortlisted_count >= 1:
        badges.append({"id": "shortlisted", "label": "ATS Shortlisted", "tier": "success"})
    if best_ats >= 80:
        badges.append({"id": "ats_elite", "label": "80%+ ATS Elite", "tier": "warning"})
    if completed_exams >= 1:
        badges.append({"id": "coder", "label": "Exam Finisher", "tier": "info"})
    if completed_interviews >= 1:
        badges.append({"id": "interviewer", "label": "AI Interviewee", "tier": "purple"})

    # Build 24-week activity grid (last 168 days)
    today = datetime.now(timezone.utc).date()
    heatmap = []
    for offset in range(167, -1, -1):
        d = today - timedelta(days=offset)
        ds = d.strftime("%Y-%m-%d")
        heatmap.append({"date": ds, "count": activity_dates.get(ds, 0)})

    top_skills = sorted(
        [{"name": k, "count": v} for k, v in skills_counts.items()],
        key=lambda x: x["count"],
        reverse=True,
    )[:8]

    return {
        "name": name,
        "email": email,
        "role": current_user.get("role", "user"),
        "college": college or "Not specified",
        "year": grad_year or "",
        "joined_at": _to_date_str(current_user.get("created_at")),
        "total_candidates": max(1, total_candidates),
        "avg_ats_score": avg_ats,
        "best_ats_score": best_ats,
        "shortlisted_count": shortlisted_count,
        "course_applications_count": len(course_apps),
        "job_applications_count": len(job_apps),
        "completed_exams": completed_exams,
        "total_exams": len(assignments_list),
        "avg_exam_score": avg_exam_score,
        "completed_interviews": completed_interviews,
        "total_interviews": len(interviews_list),
        "total_submissions": len(course_apps) + len(job_apps) + completed_exams + completed_interviews,
        "active_days": len(activity_dates),
        "badges": badges,
        "top_skills": top_skills,
        "ats_history": (course_apps + job_apps)[-12:],
        "assessment_graph": assessment_graph,
        "heatmap": heatmap,
    }
