import os
import re
import json
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional
import httpx
from dotenv import load_dotenv

# Ensure .env is resolved regardless of working directory
env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)

logger = logging.getLogger("resume.ats")

GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip().strip('"').strip("'")

_STOP_WORDS = {
    "and", "the", "for", "with", "from", "that", "this", "into", "using", "based",
    "course", "track", "program", "training", "learning", "comprehensive", "modern",
    "fundamentals", "basics", "advanced", "intermediate", "beginner", "overview",
    "covers", "covering", "build", "building", "real", "world", "applications",
    "development", "systems", "architecture", "hands", "project", "projects",
    "skills", "students", "candidate", "complete", "guide", "introduction",
}

_TECH_SKILLS_TAXONOMY = [
    "python", "java", "javascript", "typescript", "c++", "c#", "go", "rust", "sql",
    "fastapi", "django", "flask", "react", "angular", "vue", "node.js", "nodejs", "express",
    "mongodb", "postgresql", "mysql", "redis", "sqlite", "firebase",
    "html", "css", "tailwind", "bootstrap", "rest", "api", "graphql",
    "docker", "kubernetes", "aws", "azure", "gcp", "git", "github", "ci/cd", "linux",
    "machine learning", "deep learning", "nlp", "tensorflow", "pytorch", "scikit-learn",
    "pandas", "numpy", "opencv", "llm", "generative ai", "data structures", "algorithms",
]


def _extract_json_from_text(raw_text: str) -> dict:
    if not raw_text:
        return {}
    cleaned = raw_text.strip()
    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned)
    if match:
        try:
            return json.loads(match.group(1).strip())
        except Exception:
            pass
    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        try:
            return json.loads(cleaned[first_brace:last_brace + 1])
        except Exception:
            pass
    try:
        return json.loads(cleaned)
    except Exception:
        return {}


def _extract_topic_keywords(text: str) -> List[str]:
    if not text:
        return []
    tokens = re.findall(r"[a-zA-Z][a-zA-Z0-9+#.\-]{1,}", text.lower())
    seen = set()
    keywords: List[str] = []
    for tok in tokens:
        clean = tok.strip(".,-")
        if len(clean) < 2 or clean in _STOP_WORDS:
            continue
        if clean not in seen:
            seen.add(clean)
            keywords.append(clean)
    return keywords


def _keyword_in_text(keyword: str, normalized_resume: str) -> bool:
    escaped = re.escape(keyword)
    return bool(re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", normalized_resume))


def _compute_objective_ats_score(
    resume_text: str,
    course_title: str,
    course_description: str,
    prerequisites: Optional[List[str]] = None,
    syllabus: Optional[List[str]] = None,
    layout_metrics: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Implements the 100-point ATS scoring distribution:
      1. Job description / course keyword matching : 25
      2. Technical skills matching                 : 20
      3. Experience and internships                : 15
      4. Projects and practical knowledge          : 15
      5. Education qualifications                  : 10
      6. Resume formatting                         : 10
      7. Resume structure and completeness         :  5
      Total                                        : 100
    """
    raw_resume = (resume_text or "").strip()
    norm_resume = raw_resume.lower()
    words = re.findall(r"\b\w+\b", norm_resume)
    word_count = len(words)

    fmt_pts = float((layout_metrics or {}).get("formatting_score", 4.0))
    fmt_pts = round(max(0.0, min(10.0, fmt_pts)), 1)

    if word_count < 15 or "no extractable text was found" in norm_resume:
        low_score = max(5, min(18, int(round(fmt_pts))))
        return {
            "objective_score": low_score,
            "keyword_matching": 0.0,
            "technical_skills": 0.0,
            "experience_internships": 0.0,
            "projects_practical": 0.0,
            "education_qualifications": 0.0,
            "resume_formatting": fmt_pts,
            "resume_structure": 0.0,
            "matched_topics": [],
            "missing_topics": _extract_topic_keywords(course_title)[:6],
            "matched_skills": [],
            "missing_resume_items": ["Resume text could not be extracted; upload a selectable-text PDF or DOCX file."],
            "word_count": word_count,
        }

    # 1. Job description / course keyword matching (0-25 pts)
    title_topics = _extract_topic_keywords(course_title)
    extra_text = " ".join([
        course_description or "",
        " ".join(prerequisites or []),
        " ".join(syllabus or []),
    ])
    detail_topics = [kw for kw in _extract_topic_keywords(extra_text) if kw not in title_topics]

    matched_title = [kw for kw in title_topics if _keyword_in_text(kw, norm_resume)]
    matched_detail = [kw for kw in detail_topics if _keyword_in_text(kw, norm_resume)]
    missing_title = [kw for kw in title_topics if kw not in matched_title]
    missing_detail = [kw for kw in detail_topics if kw not in matched_detail]

    total_weight = (len(title_topics) * 2.0) + (len(detail_topics) * 1.0)
    matched_weight = (len(matched_title) * 2.0) + (len(matched_detail) * 1.0)
    if total_weight > 0:
        topic_ratio = min(1.0, matched_weight / total_weight)
        title_ratio = (len(matched_title) / len(title_topics)) if title_topics else topic_ratio
        keyword_score = round((0.6 * title_ratio + 0.4 * topic_ratio) * 25.0, 1)
    else:
        keyword_score = 12.5

    # 2. Technical skills matching (0-20 pts)
    course_tech = [sk for sk in _TECH_SKILLS_TAXONOMY if _keyword_in_text(sk, f"{course_title} {extra_text}".lower())]
    resume_tech = [sk for sk in _TECH_SKILLS_TAXONOMY if _keyword_in_text(sk, norm_resume)]
    has_cert = any(m in norm_resume for m in ("certification", "certified", "certificate"))
    has_soft = any(m in norm_resume for m in ("communication", "teamwork", "leadership", "problem solving", "collaboration"))

    if course_tech:
        matched_course_tech = [sk for sk in course_tech if sk in resume_tech]
        tech_ratio = len(matched_course_tech) / len(course_tech)
        tech_pts = tech_ratio * 14.0 + min(4.0, len(resume_tech) * 0.5)
    else:
        tech_pts = min(18.0, len(resume_tech) * 1.8)
    if has_cert:
        tech_pts += 1.0
    if has_soft:
        tech_pts += 1.0
    skills_score = round(min(20.0, tech_pts), 1)

    # 3. Experience and internships (0-15 pts)
    exp_pts = 0.0
    if any(m in norm_resume for m in ("experience", "work history", "employment")):
        exp_pts += 4.0
    if any(m in norm_resume for m in ("internship", "intern", "trainee")):
        exp_pts += 4.0
    if re.search(r"\b(20\d{2}\s*[-–to]+\s*(20\d{2}|present|current)|\d+\+?\s*(years?|yrs?|months?))\b", norm_resume):
        exp_pts += 4.0
    action_verbs = ("developed", "engineered", "implemented", "designed", "deployed", "built", "optimized", "managed")
    verb_hits = sum(1 for v in action_verbs if v in norm_resume)
    exp_pts += min(3.0, verb_hits * 0.75)
    experience_score = round(min(15.0, exp_pts), 1)

    # 4. Projects and practical knowledge (0-15 pts)
    proj_pts = 0.0
    if any(m in norm_resume for m in ("projects", "project", "portfolio", "github")):
        proj_pts += 5.0
    if any(m in norm_resume for m in ("technologies", "tech stack", "built using", "implemented using", "architecture")):
        proj_pts += 4.0
    quant_hits = len(re.findall(r"\b\d+(?:\.\d+)?%|\b\d+\+\b", raw_resume))
    proj_pts += min(4.0, quant_hits * 1.35)
    if word_count >= 200:
        proj_pts += 2.0
    elif word_count >= 100:
        proj_pts += 1.0
    projects_score = round(min(15.0, proj_pts), 1)

    # 5. Education qualifications (0-10 pts)
    edu_pts = 0.0
    if any(m in norm_resume for m in ("education", "university", "college", "institute")):
        edu_pts += 3.0
    if any(m in norm_resume for m in ("b.tech", "b.e", "bachelor", "m.tech", "master", "mca", "bca", "b.sc", "degree")):
        edu_pts += 3.0
    if any(m in norm_resume for m in ("computer science", "cse", "information technology", "ai", "data science", "ece", "engineering")):
        edu_pts += 2.0
    if re.search(r"\b(cgpa|gpa|percentage|\d\.\d{1,2}\s*/\s*10|\d{2}%)\b", norm_resume):
        edu_pts += 2.0
    education_score = round(min(10.0, edu_pts), 1)

    # 6. Resume formatting (0-10 pts) -> fmt_pts from extract_resume_layout_metrics

    # 7. Resume structure and completeness (0-5 pts) across 8 sections
    section_checks = [
        ("Contact Information (Email / Phone)", bool(re.search(r"@|\+?\d{7,}", norm_resume))),
        ("Professional Summary / Objective", any(m in norm_resume for m in ("summary", "objective", "profile", "about me"))),
        ("Dedicated Skills Section", any(m in norm_resume for m in ("skills", "technologies", "tech stack"))),
        ("Education Section", any(m in norm_resume for m in ("education", "university", "college", "degree"))),
        ("Work Experience / Internships", any(m in norm_resume for m in ("experience", "internship", "employment"))),
        ("Projects Section", any(m in norm_resume for m in ("projects", "portfolio"))),
        ("Certifications", any(m in norm_resume for m in ("certification", "certified", "certificate"))),
        ("Achievements / Measurable Results", any(m in norm_resume for m in ("achievement", "award", "hackathon", "honor")) or quant_hits > 0),
    ]
    sections_present = sum(1 for _, present in section_checks if present)
    structure_score = round((sections_present / len(section_checks)) * 5.0, 1)

    missing_resume_items: List[str] = [
        f"Missing section: {label}" for label, present in section_checks if not present
    ]
    if quant_hits == 0:
        missing_resume_items.append("Add measurable impact/metrics (e.g., percentages, project outcomes, numbers).")
    if word_count < 180:
        missing_resume_items.append(f"Resume text is short ({word_count} words); expand project & experience details.")
    if layout_metrics:
        if layout_metrics.get("columns_detected", 1) > 1:
            missing_resume_items.append("Multi-column layout detected; single-column format is more ATS-compatible.")
        if layout_metrics.get("bullet_points_count", 0) < 3:
            missing_resume_items.append("Add standard bullet points to organize responsibilities and achievements.")
        l_in = layout_metrics.get("left_margin_in")
        r_in = layout_metrics.get("right_margin_in")
        if l_in is not None and r_in is not None and (l_in < 0.4 or r_in < 0.4 or abs(l_in - r_in) > 0.25):
            missing_resume_items.append(f"Adjust side margins to 0.5–1.0 inch (detected L:{l_in} in, R:{r_in} in).")
    if missing_title or missing_detail:
        top_missing = (missing_title + missing_detail)[:6]
        missing_resume_items.append(f"Missing target keywords: {', '.join(top_missing)}")

    # Per-category specific missing details (what is actually missing on the resume)
    kw_missing = (missing_title + missing_detail)[:5]
    missing_course_tech = [sk for sk in course_tech if sk not in resume_tech][:5] if course_tech else []
    skill_gaps = list(missing_course_tech)
    if not has_cert:
        skill_gaps.append("Certifications")
    if not has_soft:
        skill_gaps.append("Soft skills")

    exp_gaps = []
    if not any(m in norm_resume for m in ("experience", "work history", "employment")):
        exp_gaps.append("Work experience section")
    if not any(m in norm_resume for m in ("internship", "intern", "trainee")):
        exp_gaps.append("Internship details")
    if not re.search(r"\b(20\d{2}\s*[-–to]+\s*(20\d{2}|present|current)|\d+\+?\s*(years?|yrs?|months?))\b", norm_resume):
        exp_gaps.append("Employment duration / dates")

    proj_gaps = []
    if not any(m in norm_resume for m in ("projects", "project", "portfolio", "github")):
        proj_gaps.append("Projects section")
    if not any(m in norm_resume for m in ("technologies", "tech stack", "built using", "implemented using", "architecture")):
        proj_gaps.append("Technologies used in projects")
    if quant_hits == 0:
        proj_gaps.append("Measurable results / metrics (%)")

    edu_gaps = []
    if not any(m in norm_resume for m in ("b.tech", "b.e", "bachelor", "m.tech", "master", "mca", "bca", "b.sc", "degree")):
        edu_gaps.append("Degree name")
    if not any(m in norm_resume for m in ("computer science", "cse", "information technology", "ai", "data science", "ece", "engineering")):
        edu_gaps.append("Branch / specialization")
    if not re.search(r"\b(cgpa|gpa|percentage|\d\.\d{1,2}\s*/\s*10|\d{2}%)\b", norm_resume):
        edu_gaps.append("CGPA / percentage")

    fmt_gaps = []
    if layout_metrics:
        l_in = layout_metrics.get("left_margin_in")
        r_in = layout_metrics.get("right_margin_in")
        if l_in is not None and r_in is not None and (l_in < 0.45 or r_in < 0.45 or l_in > 1.05 or r_in > 1.05 or abs(l_in - r_in) > 0.2):
            fmt_gaps.append(f"Side margins L:{l_in} in, R:{r_in} in (use 0.5–1.0 in)")
        if layout_metrics.get("columns_detected", 1) > 1:
            fmt_gaps.append("Multi-column layout (use single column)")
        if layout_metrics.get("bullet_points_count", 0) < 3:
            fmt_gaps.append("Standard bullet points")

    struct_gaps = [label for label, present in section_checks if not present]

    category_missing = {
        "keywords": ", ".join(kw_missing) if kw_missing else "All primary keywords covered",
        "skills": ", ".join(skill_gaps[:4]) if skill_gaps else "All core skills covered",
        "experience": ", ".join(exp_gaps) if exp_gaps else "Experience details complete",
        "projects": ", ".join(proj_gaps) if proj_gaps else "Project details complete",
        "education": ", ".join(edu_gaps) if edu_gaps else "Education details complete",
        "formatting": ", ".join(fmt_gaps) if fmt_gaps else "ATS-friendly formatting",
        "structure": ", ".join(struct_gaps) if struct_gaps else "All core sections present",
    }

    total_score = int(round(max(0.0, min(100.0, (
        keyword_score
        + skills_score
        + experience_score
        + projects_score
        + education_score
        + fmt_pts
        + structure_score
    )))))

    return {
        "objective_score": total_score,
        "keyword_matching": keyword_score,
        "technical_skills": skills_score,
        "experience_internships": experience_score,
        "projects_practical": projects_score,
        "education_qualifications": education_score,
        "resume_formatting": fmt_pts,
        "resume_structure": structure_score,
        "matched_topics": (matched_title + matched_detail)[:12],
        "missing_topics": (missing_title + missing_detail)[:8],
        "matched_skills": resume_tech[:12],
        "missing_resume_items": missing_resume_items,
        "category_missing": category_missing,
        "word_count": word_count,
    }


async def run_ats_evaluation(
    resume_text: str,
    course_title: str,
    course_description: str,
    prerequisites: Optional[List[str]] = None,
    syllabus: Optional[List[str]] = None,
    layout_metrics: Optional[Dict[str, Any]] = None,
) -> dict:
    """
    Runs the full 7-step ATS resume scoring process:
      - Text & Section Extraction
      - Formatting & Side-Margin Analysis (10 pts)
      - Keyword Matching (25 pts) & Technical Skills (20 pts)
      - Experience/Internships (15 pts), Projects (15 pts), Education (10 pts), Structure (5 pts)
      - Candidate Ranking & Gemini AI Grounded Evaluation
    """
    obj = _compute_objective_ats_score(
        resume_text=resume_text,
        course_title=course_title,
        course_description=course_description,
        prerequisites=prerequisites,
        syllabus=syllabus,
        layout_metrics=layout_metrics,
    )

    margin_summary = "Not measured"
    if layout_metrics and layout_metrics.get("left_margin_in") is not None:
        margin_summary = (
            f"Left: {layout_metrics['left_margin_in']}\", Right: {layout_metrics['right_margin_in']}\" "
            f"({layout_metrics.get('margin_status', '')}, Formatting: {obj['resume_formatting']}/10)"
        )

    system_instruction = (
        "You are an expert ATS Resume Analysis AI. Evaluate the candidate's resume across the 100-point "
        "ATS rubric (Keyword Matching 25, Technical Skills 20, Experience & Internships 15, Projects 15, "
        "Education 10, Formatting 10, Structure 5). Output must be strictly valid JSON."
    )

    evaluation_prompt = f"""
Target Course / Job Description:
- Title (Main Topics): {course_title}
- Overview: {course_description}
- Prerequisites: {', '.join(prerequisites or [])}
- Syllabus Topics: {', '.join(syllabus or [])}

Pre-computed Objective ATS Breakdown ({obj['objective_score']}/100):
- Job Description Keyword Matching: {obj['keyword_matching']}/25 (Matched: {', '.join(obj['matched_topics']) or 'None'}; Missing: {', '.join(obj['missing_topics']) or 'None'})
- Technical Skills Matching: {obj['technical_skills']}/20 (Detected: {', '.join(obj['matched_skills']) or 'None'})
- Experience & Internships: {obj['experience_internships']}/15
- Projects & Practical Knowledge: {obj['projects_practical']}/15
- Education Qualifications: {obj['education_qualifications']}/10
- Resume Formatting & Margins: {obj['resume_formatting']}/10 ({margin_summary})
- Resume Structure & Completeness: {obj['resume_structure']}/5

Candidate Resume:
{resume_text[:4500]}

Return this exact JSON structure:
{{
  "ats_score": 0,
  "strengths": ["Item 1", "Item 2"],
  "missing_skills": ["Item 1", "Item 2"],
  "recommendation": "Brief evaluation verdict"
}}
"""

    score_breakdown = {
        "keyword_matching_25": obj["keyword_matching"],
        "technical_skills_20": obj["technical_skills"],
        "experience_internships_15": obj["experience_internships"],
        "projects_practical_15": obj["projects_practical"],
        "education_qualifications_10": obj["education_qualifications"],
        "resume_formatting_10": obj["resume_formatting"],
        "resume_structure_5": obj["resume_structure"],
        "objective_score": obj["objective_score"],
        "category_missing": obj.get("category_missing", {}),
    }

    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or GEMINI_API_KEY
    if key:
        gemini_models = [
            "gemini-2.5-flash",
            "gemini-2.0-flash",
            "gemini-flash-latest",
        ]
        async with httpx.AsyncClient(timeout=12.0) as client:
            for model in gemini_models:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
                payload = {
                    "contents": [{"parts": [{"text": f"{system_instruction}\n\n{evaluation_prompt}"}]}],
                    "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
                }
                try:
                    resp = await client.post(url, json=payload)
                    if resp.status_code == 200:
                        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                        parsed = _extract_json_from_text(text)
                        if parsed and "ats_score" in parsed:
                            ai_score = max(0, min(100, int(round(float(parsed["ats_score"])))))
                            final_score = int(round(0.65 * ai_score + 0.35 * obj["objective_score"]))
                            final_score = max(0, min(100, final_score))
                            score_breakdown["ai_score"] = ai_score
                            logger.info(
                                f"[ATS GEMINI SUCCESS] {model}: ai={ai_score}, obj={obj['objective_score']}, final={final_score}"
                            )
                            return {
                                "ats_score": final_score,
                                "strengths": parsed.get("strengths") or [f"Matched course topics: {', '.join(obj['matched_topics'][:5])}"],
                                "missing_skills": parsed.get("missing_skills") or obj["missing_topics"][:5],
                                "recommendation": parsed.get("recommendation", "Evaluation completed via 100-point ATS & Gemini AI analysis."),
                                "layout_metrics": layout_metrics or {},
                                "matched_topics": obj["matched_topics"],
                                "matched_skills": obj["matched_skills"],
                                "missing_resume_items": obj.get("missing_resume_items", []),
                                "score_breakdown": score_breakdown,
                            }
                    else:
                        logger.warning(f"[ATS GEMINI {model} FAILED] HTTP {resp.status_code}: {resp.text[:200]}")
                except Exception as e:
                    logger.error(f"[ATS GEMINI {model} EXCEPTION] {e}")

    strengths = []
    if obj["matched_topics"]:
        strengths.append(f"Matched course topics: {', '.join(obj['matched_topics'][:6])}")
    if obj["matched_skills"]:
        strengths.append(f"Technical skills detected: {', '.join(obj['matched_skills'][:6])}")
    if layout_metrics and layout_metrics.get("left_margin_in") is not None:
        strengths.append(
            f"{layout_metrics.get('margin_status')} (L: {layout_metrics['left_margin_in']}\", R: {layout_metrics['right_margin_in']}\", Formatting: {obj['resume_formatting']}/10)"
        )
    if not strengths:
        strengths.append("Resume processed for 100-point ATS evaluation")

    missing_skills = obj["missing_topics"][:5] if obj["missing_topics"] else ["Deeper hands-on alignment with course topics"]
    score_val = obj["objective_score"]
    verdict = (
        "Shortlisted: Strong alignment across course keywords, technical skills, projects, and ATS formatting."
        if score_val >= 70
        else (
            "Moderate Match: Partial alignment with course requirements; strengthen missing skills and project outcomes."
            if score_val >= 45
            else "Low Match: Insufficient alignment with course topics, skills, or ATS resume structure."
        )
    )

    return {
        "ats_score": score_val,
        "strengths": strengths,
        "missing_skills": missing_skills,
        "recommendation": verdict,
        "layout_metrics": layout_metrics or {},
        "matched_topics": obj["matched_topics"],
        "matched_skills": obj["matched_skills"],
        "missing_resume_items": obj.get("missing_resume_items", []),
        "score_breakdown": score_breakdown,
    }
