import re
from typing import List, Dict, Any, Optional, Tuple
from backend.config import SCORE_DISTRIBUTION, SCORE_DISTRIBUTION_LEGACY, MAX_TOTAL_SCORE

# Trọng số tương đối & xác suất giải đúng tiên nghiệm theo chuẩn khảo thí IRT
DIFFICULTY_WEIGHTS = {
    "easy": 0.8,        # Nhận biết
    "medium": 1.0,      # Thông hiểu
    "hard": 1.25,       # Vận dụng
    "very_hard": 1.5    # Vận dụng cao
}

DIFFICULTY_PRIOR_PASS_RATE = {
    "easy": 0.80,       # Khoảng 80% thí sinh giải đúng -> trọng số thấp
    "medium": 0.60,     # Khoảng 60% thí sinh giải đúng -> trọng số trung bình
    "hard": 0.35,       # Khoảng 35% thí sinh giải đúng -> trọng số cao
    "very_hard": 0.20   # Khoảng 20% thí sinh giải đúng -> trọng số rất cao
}


def compute_empirical_item_stats(exam_id: str, db_session) -> Dict[int, Dict[str, float]]:
    """
    Thống kê tỷ lệ thí sinh trả lời đúng thực tế của từng câu hỏi trong đề thi từ CSDL.
    Dùng cho trọng số IRT động: càng ít thí sinh giải đúng -> điểm câu hỏi càng cao.
    """
    import json
    from backend.database import SubmissionModel

    stats: Dict[int, Dict[str, float]] = {}
    if not db_session or not exam_id:
        return stats

    try:
        rows = db_session.query(SubmissionModel.results_json).filter(
            SubmissionModel.exam_id == exam_id
        ).all()
        for (res_json,) in rows:
            if not res_json:
                continue
            try:
                res = json.loads(res_json)
            except Exception:
                continue
            for item in res.get("detailed_results", []):
                q_num = item.get("question_number")
                status = item.get("status")
                if q_num is None or status == "unanswered":
                    continue
                entry = stats.setdefault(int(q_num), {"attempts": 0.0, "correct": 0.0})
                entry["attempts"] += 1.0
                if item.get("is_correct"):
                    entry["correct"] += 1.0
                elif item.get("earned_point", 0) > 0 and item.get("max_point", 0) > 0:
                    entry["correct"] += min(1.0, item["earned_point"] / item["max_point"])
    except Exception:
        return {}

    return stats

def propagate_passages(questions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Tự động chuẩn hóa và kế thừa đoạn văn bản đọc hiểu / ngữ liệu
    cho TẤT CẢ các câu hỏi trong cùng một chùm bài đọc hoặc cụm câu hỏi.
    """
    if not questions:
        return questions
        
    q_map = {q.get("question_number"): q for q in questions if q.get("question_number") is not None}
    range_regex = re.compile(r'(?:câu(?:\s+hỏi)?|questions?)\s*(\d+)\s*(?:[-–]|to|đến)\s*(\d+)', re.IGNORECASE)

    # Đợt 1: Quét câu gốc có passage đầy đủ (> 50 ký tự) và chứa khoảng câu hỏi
    for q in questions:
        p = q.get("passage", "") or ""
        if len(p.strip()) > 50:
            m = range_regex.search(p)
            if m:
                start_num = int(m.group(1))
                end_num = int(m.group(2))
                for target_num in range(start_num, end_num + 1):
                    target_q = q_map.get(target_num)
                    if target_q and target_num != q.get("question_number"):
                        target_p = (target_q.get("passage", "") or "").strip()
                        if len(target_p) < 50 or range_regex.search(target_p):
                            target_q["passage"] = p
                        if not target_q.get("chart_image") and q.get("chart_image"):
                            target_q["chart_image"] = q["chart_image"]

    # Đợt 2: Quét các câu có placeholder chỉ rõ khoảng câu (VD: "Đoạn trích câu 11 - 15")
    for q in questions:
        p = (q.get("passage", "") or "").strip()
        if 0 < len(p) < 50:
            m = range_regex.search(p)
            if m:
                root_num = int(m.group(1))
                root_q = q_map.get(root_num)
                if root_q and root_q.get("passage") and len(root_q["passage"].strip()) > 50:
                    q["passage"] = root_q["passage"]
                    if not q.get("chart_image") and root_q.get("chart_image"):
                        q["chart_image"] = root_q["chart_image"]

    return questions


def _detect_vact_structure(questions: List[Dict[str, Any]]) -> Tuple[bool, Dict[str, float]]:
    """
    Nhận diện đề V-ACT 2026 (60-30-30 = 600-300-300đ) hay đề cấu trúc cũ (40-30-50 = 400-300-500đ).
    Trả về: (is_vact_2026, dist_map)
    """
    sec_ids = {q.get("section_id", "") for q in questions}
    has_2026_ids = bool(sec_ids.intersection({
        "part_1_vietnamese", "part_1_english", "part_2_math",
        "part_3_logic_data", "part_3_scientific_reasoning",
        "section_2_math", "section_3_scientific_thinking"
    }))
    if has_2026_ids:
        return True, {
            "sec1": 600.0,
            "sec2": 300.0,
            "sec3": 300.0
        }

    # Kiểm tra nếu nhiều hơn 45 câu ngôn ngữ hoặc <= 35 câu phần 3 thì là V-ACT 2026
    legacy_sec3_count = sum(1 for q in questions if q.get("section_id") == "section_3_problem_solving")
    if legacy_sec3_count >= 40:
        return False, {
            "sec1": 400.0,
            "sec2": 300.0,
            "sec3": 500.0
        }

    return True, {
        "sec1": 600.0,
        "sec2": 300.0,
        "sec3": 300.0
    }


def _resolve_vact_section_bucket(q: Dict[str, Any], is_vact_2026: bool) -> str:
    """Ánh xạ mỗi câu hỏi V-ACT vào đúng 1 trong 3 nhóm chuẩn: sec1, sec2, sec3"""
    sec_id = (q.get("section_id") or "").lower()
    q_num = q.get("question_number", 1)

    if sec_id in ("section_1_language", "part_1_vietnamese", "part_1_english"):
        return "sec1"
    if sec_id in ("section_2_math", "part_2_math", "section_2_logic_data"):
        return "sec2"
    if sec_id in ("section_3_scientific_thinking", "part_3_logic_data", "part_3_scientific_reasoning", "section_3_problem_solving"):
        return "sec3"

    if is_vact_2026:
        if q_num <= 60:
            return "sec1"
        elif q_num <= 90:
            return "sec2"
        return "sec3"
    else:
        if q_num <= 40:
            return "sec1"
        elif q_num <= 70:
            return "sec2"
        return "sec3"


def calculate_question_weights(
    questions: List[Dict[str, Any]],
    max_total_score: float = 1200.0,
    empirical_stats: Optional[Dict[int, Dict[str, float]]] = None
) -> Dict[int, float]:
    """
    Tính toán trọng số điểm số IRT cho từng câu hỏi:
    - Nếu max_total_score <= 20.0 (Kỳ thi SPT): thang 10.0
    - Nếu V-ACT (1200.0): trọng số tỷ lệ nghịch với tỷ lệ thí sinh trả lời đúng (càng ít người giải đúng -> điểm càng cao),
      kết hợp tiên nghiệm độ khó (easy/medium/hard/very_hard) và dữ liệu thực nghiệm thí sinh,
      chuẩn hóa về đúng 600 - 300 - 300 (V-ACT 2026) hoặc 400 - 300 - 500 (cấu trúc cũ).
    """
    if max_total_score <= 20.0: # Dành cho SPT hoặc thang 10
        weights = {}
        for q in questions:
            q_num = q.get("question_number", 1)
            if "points" in q and q["points"] is not None:
                weights[q_num] = float(q["points"])
            else:
                q_type = q.get("question_type", "multiple_choice")
                if q_type in ("true_false", "essay"):
                    weights[q_num] = 1.0
                else:
                    weights[q_num] = 0.25
        return weights

    is_vact_2026, dist_map = _detect_vact_structure(questions)
    sections = {"sec1": [], "sec2": [], "sec3": []}

    for q in questions:
        bucket = _resolve_vact_section_bucket(q, is_vact_2026)
        sections[bucket].append(q)

    question_point_map = {}

    for sec_key, sec_questions in sections.items():
        if not sec_questions:
            continue
        max_sec_score = dist_map[sec_key]

        total_raw_weight = 0.0
        raw_weights = {}
        for q in sec_questions:
            q_num = q["question_number"]
            diff = q.get("difficulty", "medium")
            p0 = DIFFICULTY_PRIOR_PASS_RATE.get(diff, 0.60)
            stat = (empirical_stats or {}).get(q_num, {})
            obs_attempts = float(stat.get("attempts", 0.0))
            obs_correct = float(stat.get("correct", 0.0))
            prior_n = 5.0
            emp_pass_rate = (p0 * prior_n + obs_correct) / (prior_n + obs_attempts)
            emp_pass_rate = min(0.95, max(0.08, emp_pass_rate))
            # Trọng số IRT: câu có tỷ lệ giải đúng càng thấp thì điểm càng cao
            w = 0.4 + 1.35 * (1.0 - emp_pass_rate)
            raw_weights[q_num] = w
            total_raw_weight += w

        scale_factor = max_sec_score / total_raw_weight if total_raw_weight > 0 else 1.0
        for q_num, w in raw_weights.items():
            question_point_map[q_num] = round(w * scale_factor, 2)

    for sec_key, sec_questions in sections.items():
        if not sec_questions:
            continue
        expected_score = dist_map[sec_key]
        actual_sum = sum(question_point_map[q["question_number"]] for q in sec_questions)
        diff = round(expected_score - actual_sum, 2)
        if abs(diff) > 0 and sec_questions:
            last_q_num = sec_questions[-1]["question_number"]
            question_point_map[last_q_num] = round(question_point_map[last_q_num] + diff, 2)

    return question_point_map


def _normalize_str(val: Any) -> str:
    if val is None:
        return ""
    s = str(val).strip().lower()
    # Thay thế dấu phẩy thập phân thành dấu chấm để so khớp số
    s = re.sub(r'(\d+),(\d+)', r'\1.\2', s)
    return s


def grade_submission(
    questions: List[Dict[str, Any]], 
    user_answers: Dict[str, Any],
    exam_type: str = "vact",
    max_score: float = 1200.0,
    empirical_stats: Optional[Dict[int, Dict[str, float]]] = None
) -> Dict[str, Any]:
    """
    Chấm bài thi theo phương pháp khảo thí chuẩn hóa IRT:
    - Hỗ trợ cả V-ACT (thang 1200) và SPT (thang 10 điểm)
    - Trọng số IRT động dựa trên độ khó và tỷ lệ thí sinh giải đúng từng câu
    - Hỗ trợ trắc nghiệm A/B/C/D, trắc nghiệm Đúng/Sai bậc thang, và câu điền đáp số
    """
    is_spt = (exam_type == "spt" or max_score <= 20.0)
    actual_max_score = 10.0 if is_spt else 1200.0
    is_vact_2026, dist_map = _detect_vact_structure(questions) if not is_spt else (False, {"sec1": 4.0, "sec2": 2.0, "sec3": 4.0})

    DOMAIN_LABELS = {
        "vietnamese": "Tiếng Việt",
        "english": "Tiếng Anh",
        "math": "Toán học",
        "logic": "Logic & Số liệu",
        "data_analysis": "Phân tích Số liệu",
        "chemistry": "Hóa học",
        "physics": "Vật lý",
        "biology": "Sinh học",
        "history": "Lịch sử",
        "geography": "Địa lí",
        "civics_law": "Kinh tế & Pháp luật"
    }

    weights = calculate_question_weights(questions, actual_max_score, empirical_stats=empirical_stats)
    
    total_score = 0.0
    sec1_score = 0.0
    sec2_score = 0.0
    sec3_score = 0.0
    
    correct_count = 0
    partial_count = 0
    wrong_count = 0
    unanswered_count = 0
    
    detailed_results = []
    domain_stats = {}

    for q in questions:
        q_num = q["question_number"]
        domain = q.get("domain", "general")
        sec_id = q.get("section_id", "section_1")
        q_type = q.get("question_type", "multiple_choice")
        q_point = weights.get(q_num, 0.25 if is_spt else 10.0)
        
        user_ans = user_answers.get(str(q_num))
        if user_ans is None:
            user_ans = user_answers.get(q_num)

        earned_point = 0.0
        is_correct = False
        is_partial = False
        status = "unanswered"

        # -------------------------------------------------------------
        # DẠNG 1: TRẮC NGHIỆM ĐÚNG / SAI 4 Ý (TRUE / FALSE MATRIX)
        # -------------------------------------------------------------
        if q_type == "true_false" or isinstance(q.get("correct_answer"), dict):
            q_type = "true_false"
            correct_map = q.get("correct_answer", {})
            # correct_map e.g. {"a": "Đ", "b": "S", "c": "S", "d": "Đ"} or True/False
            user_map = user_ans if isinstance(user_ans, dict) else {}
            
            sub_matches = 0
            sub_total = len(correct_map) if correct_map else 4

            if not user_map:
                status = "unanswered"
                unanswered_count += 1
            else:
                for sub_key in ["a", "b", "c", "d"]:
                    c_val = str(correct_map.get(sub_key, "")).strip().upper()
                    u_val = str(user_map.get(sub_key, "")).strip().upper()
                    # Chuẩn hóa Đúng/Sai hoặc D/S hoặc True/False
                    c_is_true = c_val in ["Đ", "D", "TRUE", "T", "1"]
                    u_is_true = u_val in ["Đ", "D", "TRUE", "T", "1"]
                    if u_val and (c_is_true == u_is_true):
                        sub_matches += 1

                # Biểu điểm bậc thang chuẩn của ĐH Sư phạm Hà Nội:
                # 1 ý đúng = 0,1đ | 2 ý đúng = 0,25đ | 3 ý đúng = 0,5đ | 4 ý đúng = 1,0đ
                if sub_matches == 4:
                    earned_point = q_point
                    is_correct = True
                    correct_count += 1
                    status = "correct"
                elif sub_matches == 3:
                    earned_point = round(q_point * 0.5, 2)
                    is_partial = True
                    partial_count += 1
                    status = "partial"
                elif sub_matches == 2:
                    earned_point = round(q_point * 0.25, 2)
                    is_partial = True
                    partial_count += 1
                    status = "partial"
                elif sub_matches == 1:
                    earned_point = round(q_point * 0.1, 2)
                    is_partial = True
                    partial_count += 1
                    status = "partial"
                else:
                    wrong_count += 1
                    status = "wrong"

        # -------------------------------------------------------------
        # DẠNG 2: ĐIỀN ĐÁP SỐ / TRẢ LỜI NGẮN (SHORT ANSWER)
        # -------------------------------------------------------------
        elif q_type in ["short_answer", "fill_blank"]:
            q_type = "short_answer"
            correct_raw = q.get("correct_answer", "")
            accepted_answers = q.get("accepted_answers", [])
            if not accepted_answers:
                accepted_answers = [correct_raw]

            if user_ans is None or str(user_ans).strip() == "":
                status = "unanswered"
                unanswered_count += 1
            else:
                norm_u = _normalize_str(user_ans)
                match = False
                for ans_candidate in accepted_answers:
                    norm_c = _normalize_str(ans_candidate)
                    if norm_u == norm_c:
                        match = True
                        break
                    # So khớp số học nếu là số float
                    try:
                        if abs(float(norm_u) - float(norm_c)) < 1e-4:
                            match = True
                            break
                    except ValueError:
                        pass

                if match:
                    earned_point = q_point
                    is_correct = True
                    correct_count += 1
                    status = "correct"
                else:
                    wrong_count += 1
                    status = "wrong"

        # -------------------------------------------------------------
        # DẠNG 3: TỰ LUẬN (ESSAY) - CHẤM ĐIỂM BẰNG AI THEO BAREM KHẢO THÍ
        # -------------------------------------------------------------
        elif q_type == "essay":
            q_type = "essay"
            essay_text = str(user_ans).strip() if user_ans is not None else ""
            if not essay_text:
                status = "unanswered"
                unanswered_count += 1
            else:
                from backend.exam_engine.essay_grader import grade_essay_with_ai
                rubric = q.get("correct_answer") or q.get("explanation") or "Đánh giá các bước giải và lập luận tự luận theo barem chuẩn."
                eval_res = grade_essay_with_ai(
                    prompt=q.get("prompt", ""),
                    student_essay=essay_text,
                    official_rubric=str(rubric),
                    max_points=q_point,
                    subject_domain=domain
                )
                earned_point = eval_res.get("score", 0.0)
                if earned_point >= q_point * 0.8:
                    is_correct = True
                    correct_count += 1
                    status = "correct"
                elif earned_point > 0:
                    is_partial = True
                    partial_count += 1
                    status = "partial"
                else:
                    wrong_count += 1
                    status = "wrong"
                q["ai_essay_evaluation"] = eval_res

        # -------------------------------------------------------------
        # DẠNG 4: TRẮC NGHIỆM ĐƠN LỰA CHỌN (A, B, C, D)
        # -------------------------------------------------------------
        else:
            q_type = "multiple_choice"
            correct_ans = str(q.get("correct_answer", "A")).strip().upper()
            u_ans_str = str(user_ans).strip().upper() if user_ans is not None else None

            if u_ans_str is None or u_ans_str == "":
                status = "unanswered"
                unanswered_count += 1
            elif u_ans_str == correct_ans:
                earned_point = q_point
                is_correct = True
                correct_count += 1
                status = "correct"
            else:
                wrong_count += 1
                status = "wrong"

        total_score += earned_point
        if not is_spt:
            bucket = _resolve_vact_section_bucket(q, is_vact_2026)
            if bucket == "sec1":
                sec1_score += earned_point
            elif bucket == "sec2":
                sec2_score += earned_point
            else:
                sec3_score += earned_point

        if domain not in domain_stats:
            domain_stats[domain] = {
                "name": DOMAIN_LABELS.get(domain, domain),
                "correct": 0,
                "total": 0,
                "score": 0.0,
                "max_score": 0.0
            }
        domain_stats[domain]["total"] += 1
        domain_stats[domain]["max_score"] += q_point
        if is_correct:
            domain_stats[domain]["correct"] += 1
        domain_stats[domain]["score"] += earned_point

        detailed_results.append({
            "question_number": q_num,
            "domain": domain,
            "section_id": sec_id,
            "question_type": q_type,
            "difficulty": q.get("difficulty", "medium"),
            "user_answer": user_ans,
            "correct_answer": q.get("correct_answer"),
            "is_correct": is_correct,
            "is_partial": is_partial,
            "status": status,
            "points": q_point,
            "earned_points": earned_point,
            "explanation": q.get("explanation", ""),
            "prompt": q.get("prompt", ""),
            "options": q.get("options", {}),
            "tf_statements": q.get("tf_statements", {}),
            "ai_essay_evaluation": q.get("ai_essay_evaluation")
        })

    radar_data = {}
    if is_spt:
        # Phân tích năng lực chuyên sâu đa chiều cho từng môn lẻ SPT:
        # 1. Theo 4 cấp độ tư duy nhận thức
        # 2. Theo các dạng thức câu hỏi khảo thí
        diff_labels = {
            "easy": "Nhận biết",
            "medium": "Thông hiểu",
            "hard": "Vận dụng",
            "very_hard": "Vận dụng cao"
        }
        type_labels = {
            "multiple_choice": "Trắc nghiệm khách quan",
            "true_false": "Đánh giá Đúng/Sai",
            "short_answer": "Điền đáp số ngắn",
            "essay": "Tự luận & Luận điểm"
        }

        spt_competencies = {
            "nhan_biet": {"name": "Nhận biết (Kiến thức cơ bản)", "score": 0.0, "max_score": 0.0, "correct": 0, "total": 0},
            "thong_hieu": {"name": "Thông hiểu (Bản chất khoa học)", "score": 0.0, "max_score": 0.0, "correct": 0, "total": 0},
            "van_dung": {"name": "Vận dụng (Giải quyết vấn đề)", "score": 0.0, "max_score": 0.0, "correct": 0, "total": 0},
            "van_dung_cao": {"name": "Vận dụng cao (Tư duy tổng hợp)", "score": 0.0, "max_score": 0.0, "correct": 0, "total": 0},
            "trac_nghiem": {"name": "Kỹ năng Trắc nghiệm", "score": 0.0, "max_score": 0.0, "correct": 0, "total": 0},
            "dung_sai": {"name": "Kỹ năng Đa mệnh đề Đúng/Sai", "score": 0.0, "max_score": 0.0, "correct": 0, "total": 0},
        }

        for r in detailed_results:
            diff = r.get("difficulty", "medium")
            q_t = r.get("question_type", "multiple_choice")
            pts = r.get("points", 0.25)
            earned = r.get("earned_points", 0.0)
            is_c = r.get("is_correct", False)

            # Map cognitive level
            c_key = "nhan_biet" if diff == "easy" else ("thong_hieu" if diff == "medium" else ("van_dung" if diff == "hard" else "van_dung_cao"))
            spt_competencies[c_key]["total"] += 1
            spt_competencies[c_key]["max_score"] += pts
            spt_competencies[c_key]["score"] += earned
            if is_c:
                spt_competencies[c_key]["correct"] += 1

            # Map format skill
            if q_t == "multiple_choice":
                spt_competencies["trac_nghiem"]["total"] += 1
                spt_competencies["trac_nghiem"]["max_score"] += pts
                spt_competencies["trac_nghiem"]["score"] += earned
                if is_c:
                    spt_competencies["trac_nghiem"]["correct"] += 1
            elif q_t == "true_false":
                spt_competencies["dung_sai"]["total"] += 1
                spt_competencies["dung_sai"]["max_score"] += pts
                spt_competencies["dung_sai"]["score"] += earned
                if is_c:
                    spt_competencies["dung_sai"]["correct"] += 1

        for c_key, c_val in spt_competencies.items():
            pct = round((c_val["score"] / c_val["max_score"] * 100.0), 1) if c_val["max_score"] > 0 else 70.0
            radar_data[c_key] = {
                "name": c_val["name"],
                "correct": c_val["correct"],
                "total": c_val["total"],
                "score": round(c_val["score"], 2),
                "max_score": round(c_val["max_score"], 2),
                "percentage": pct
            }
    else:
        for d_key, stat in domain_stats.items():
            percentage = round((stat["score"] / stat["max_score"] * 100.0), 1) if stat["max_score"] > 0 else 0.0
            radar_data[d_key] = {
                "name": stat["name"],
                "correct": stat["correct"],
                "total": stat["total"],
                "score": round(stat["score"], 2),
                "max_score": round(stat["max_score"], 2),
                "percentage": percentage
            }

    # Tính điểm các phần cho SPT:
    part1_score = sum(r["earned_points"] for r in detailed_results if r.get("section_id") == "part_1" or r.get("question_type") == "multiple_choice")
    part2_score = sum(r["earned_points"] for r in detailed_results if r.get("section_id") == "part_2" or r.get("question_type") == "true_false")
    part3_score = sum(r["earned_points"] for r in detailed_results if r.get("section_id") == "part_3" or r.get("question_type") == "short_answer")
    part4_score = sum(r["earned_points"] for r in detailed_results if r.get("section_id") == "part_4" or r.get("question_type") == "essay")

    return {
        "total_score": round(total_score, 2),
        "max_total_score": actual_max_score,
        "is_spt": is_spt,
        "is_vact_2026": is_vact_2026 if not is_spt else False,
        "sec1_score": round(part1_score if is_spt else sec1_score, 2),
        "sec2_score": round(part2_score if is_spt else sec2_score, 2),
        "sec3_score": round(part3_score if is_spt else sec3_score, 2),
        "sec4_score": round(part4_score, 2),
        "sec1_max": dist_map["sec1"] if not is_spt else 4.0,
        "sec2_max": dist_map["sec2"] if not is_spt else 2.0,
        "sec3_max": dist_map["sec3"] if not is_spt else 4.0,
        "correct_count": correct_count,
        "partial_count": partial_count,
        "wrong_count": wrong_count,
        "unanswered_count": unanswered_count,
        "total_questions": len(questions),
        "domain_stats": radar_data,
        "detailed_results": detailed_results
    }

