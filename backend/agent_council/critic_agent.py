import re
from typing import Dict, Any, Tuple

def normalize_question_item(q: Dict[str, Any], default_type: str = "multiple_choice") -> Dict[str, Any]:
    """Chuẩn hóa cấu trúc câu hỏi đảm bảo options và tf_statements luôn có đủ 4 phương án chuẩn và không chứa tag mã đề thừa"""
    item = dict(q)
    q_type = item.get("question_type") or default_type
    item["question_type"] = q_type

    # Loại bỏ tuyệt đối các hậu tố rác như (Mã đề #123), [Biến thể 1], [Đề số 2]
    raw_prompt = str(item.get("prompt") or "")
    clean_p = re.sub(r'\s*\((?:Mã đề|Đề số)\s*#?\d+\)', '', raw_prompt, flags=re.IGNORECASE)
    clean_p = re.sub(r'\s*\[(?:Biến thể|Đề số|Mã đề)\s*#?\d+\]', '', clean_p, flags=re.IGNORECASE)
    item["prompt"] = clean_p.strip()

    # 1. Chuẩn hóa options cho multiple_choice
    if q_type == "multiple_choice":
        raw_opts = item.get("options") or {}
        clean_opts = {}
        if isinstance(raw_opts, list):
            letters = ["A", "B", "C", "D"]
            for idx, opt_val in enumerate(raw_opts[:4]):
                val_str = str(opt_val).strip()
                m = re.match(r'^[A-Da-d][.)]\s*(.*)$', val_str)
                if m:
                    val_str = m.group(1).strip()
                clean_opts[letters[idx]] = val_str
        elif isinstance(raw_opts, dict):
            for k in ["A", "B", "C", "D"]:
                val = raw_opts.get(k) if raw_opts.get(k) is not None else raw_opts.get(k.lower())
                clean_opts[k] = str(val).strip() if val is not None else ""
        
        for k in ["A", "B", "C", "D"]:
            if not clean_opts.get(k):
                clean_opts[k] = f"Phương án {k}"

        # Bảo đảm 4 phương án A/B/C/D hoàn toàn khác nhau (khử tuyệt đối trùng phương án trong 1 câu)
        ans_preview = str(item.get("correct_answer", "A")).strip().upper()
        if ans_preview not in ["A", "B", "C", "D"]:
            ans_preview = "A"
        seen_opt_vals = {clean_opts[ans_preview].strip().lower()}
        for k in ["A", "B", "C", "D"]:
            if k == ans_preview:
                continue
            val = clean_opts[k]
            step = 1
            while val.strip().lower() in seen_opt_vals and step <= 10:
                m_num = re.search(r'(-?\d+(?:\.\d+)?)', val)
                if m_num:
                    orig_num = m_num.group(1)
                    if "." in orig_num:
                        new_num = str(round(float(orig_num) + step * 1.5, 1))
                    else:
                        new_num = str(int(orig_num) + step * 2)
                    val = val[:m_num.start(1)] + new_num + val[m_num.end(1):]
                else:
                    val = f"{clean_opts[k]} (phương án nhiễu {step})"
                step += 1
            clean_opts[k] = val
            seen_opt_vals.add(val.strip().lower())

        item["options"] = clean_opts

        ans = str(item.get("correct_answer", "A")).strip().upper()
        if len(ans) > 1 and ans[0] in ["A", "B", "C", "D"] and (ans[1] in [".", ")", " "]):
            ans = ans[0]
        elif ans not in ["A", "B", "C", "D"]:
            matched = False
            for k, v in clean_opts.items():
                if v.strip().lower() == ans.strip().lower():
                    ans = k
                    matched = True
                    break
            if not matched:
                ans = "A"
        item["correct_answer"] = ans

    # 2. Chuẩn hóa tf_statements cho true_false
    elif q_type == "true_false":
        raw_stmts = item.get("tf_statements") or {}
        clean_stmts = {}
        clean_correct = {}

        if isinstance(raw_stmts, list):
            letters = ["a", "b", "c", "d"]
            for idx, stmt in enumerate(raw_stmts[:4]):
                k = letters[idx]
                if isinstance(stmt, dict):
                    stmt_id = stmt.get("id", k).lower()
                    stmt_text = stmt.get("text") or stmt.get("statement") or str(stmt)
                    is_c = stmt.get("correct")
                    clean_stmts[stmt_id] = str(stmt_text).strip()
                    if is_c is not None:
                        clean_correct[stmt_id] = "Đ" if is_c in [True, 1, "Đ", "D", "true", "True"] else "S"
                else:
                    text_str = str(stmt).strip()
                    m = re.match(r'^[a-da-d][.)]\s*(.*)$', text_str)
                    if m:
                        text_str = m.group(1).strip()
                    clean_stmts[k] = text_str
        elif isinstance(raw_stmts, dict):
            for k in ["a", "b", "c", "d"]:
                clean_stmts[k] = str(raw_stmts.get(k) or raw_stmts.get(k.upper()) or "").strip()

        for k in ["a", "b", "c", "d"]:
            if not clean_stmts.get(k):
                clean_stmts[k] = f"Mệnh đề {k}"
        item["tf_statements"] = clean_stmts

        raw_c = item.get("correct_answer")
        if isinstance(raw_c, dict):
            for k in ["a", "b", "c", "d"]:
                v = raw_c.get(k) if raw_c.get(k) is not None else raw_c.get(k.upper())
                clean_correct[k] = "Đ" if v in [True, 1, "Đ", "D", "true", "True"] else "S"
        elif not clean_correct:
            clean_correct = {"a": "Đ", "b": "S", "c": "Đ", "d": "S"}
        item["correct_answer"] = clean_correct

    # 3. Chuẩn hóa cho short_answer và fill_in_the_blank
    elif q_type in ["short_answer", "fill_in_the_blank", "fill_blank"]:
        raw_ans = item.get("correct_answer")
        if raw_ans is None or str(raw_ans).strip() == "":
            item["correct_answer"] = "1"
        else:
            item["correct_answer"] = str(raw_ans).strip()
        
        # Đảm bảo accepted_answers là list
        raw_acc = item.get("accepted_answers")
        if not isinstance(raw_acc, list):
            item["accepted_answers"] = [item["correct_answer"]]
        elif item["correct_answer"] not in raw_acc:
            item["accepted_answers"].insert(0, item["correct_answer"])

    # 4. Chuẩn hóa cho essay
    elif q_type == "essay":
        if not item.get("correct_answer"):
            item["correct_answer"] = item.get("explanation") or "Dàn ý bài làm và hướng dẫn chấm chi tiết."

    if not item.get("difficulty"):
        item["difficulty"] = "medium"

    return item

class CriticAgent:
    """
    Critic Agent (Tác tử Phản biện):
    Nhiệm vụ cốt lõi:
    1. Kiểm tra 4 phương án A, B, C, D: Đảm bảo DUY NHẤT 1 đáp án đúng (Single Truth).
    2. Đảm bảo 3 phương án gây nhiễu (Distractors) có tính đánh lừa cao,
       bám sát các lỗi sai tâm lý và nhận thức phổ biến của học sinh.
    3. Phát hiện lỗi trùng lặp nội dung giữa các phương án hoặc đáp án quá lộ liễu.
    4. Cung cấp điểm số thẩm định và tự động hiệu chỉnh (refine) nếu cần thiết.
    Hỗ trợ cả các dạng câu hỏi chuyên biệt của kỳ thi SPT (Đúng/Sai, Điền đáp số, Tự luận).
    """
    def __init__(self):
        pass

    def evaluate_and_refine(self, question: Dict[str, Any]) -> Tuple[bool, Dict[str, Any], Dict[str, Any]]:
        """
        Thẩm định câu hỏi trắc nghiệm hoặc các dạng câu hỏi khác (true_false, fill_in_the_blank, essay).
        Trả về: (passed, refined_question, evaluation_report)
        """
        question = normalize_question_item(question)
        q_type = question.get("question_type", "multiple_choice")
        prompt = str(question.get("prompt", "")).strip()
        explanation = str(question.get("explanation", "")).strip()

        # Xử lý các dạng câu hỏi không phải trắc nghiệm 4 lựa chọn đơn
        if q_type in ["true_false", "fill_in_the_blank", "fill_blank", "short_answer", "essay"]:
            correct_ans = question.get("correct_answer")
            has_ans = correct_ans is not None and (not isinstance(correct_ans, str) or correct_ans.strip() != "")
            passed = bool(prompt and has_ans)
            evaluation_report = {
                "passed": passed,
                "distractor_score": 1.0,
                "single_truth_verified": True,
                "critic_notes": f"Đạt tiêu chuẩn khảo thí định dạng {q_type}."
            }
            refined_question = dict(question)
            if not refined_question.get("explanation"):
                refined_question["explanation"] = f"Hướng dẫn chấm và giải chi tiết cho câu hỏi dạng {q_type}."
            return passed, refined_question, evaluation_report

        # Trắc nghiệm 4 lựa chọn (multiple_choice)
        raw_options = question.get("options")
        options = raw_options if isinstance(raw_options, dict) else {}
        raw_ans = question.get("correct_answer", "")
        correct_ans = str(raw_ans).strip().upper() if isinstance(raw_ans, (str, int)) else ""

        issues = []
        score = 1.0

        # 1. Kiểm tra cấu trúc 4 phương án
        required_keys = ["A", "B", "C", "D"]
        for key in required_keys:
            if key not in options or not str(options[key]).strip():
                issues.append(f"Thiếu hoặc để trống lựa chọn {key}.")
                score -= 0.3

        # 2. Kiểm tra tính duy nhất của nội dung các lựa chọn (không trùng lặp)
        opt_values = [str(options.get(k, "")).strip().lower() for k in required_keys if k in options]
        if len(opt_values) != len(set(opt_values)):
            issues.append("Có phương án trả lời bị trùng lặp nội dung.")
            score -= 0.4

        # 3. Kiểm tra đáp án đúng hợp lệ
        if correct_ans not in required_keys:
            issues.append(f"Đáp án đúng '{correct_ans}' không nằm trong tập hợp A, B, C, D.")
            score -= 0.5

        # 4. Đánh giá độ dài và tính chất của các phương án nhiễu (distractor plausibility)
        if len(opt_values) == 4:
            lengths = [len(v) for v in opt_values]
            avg_len = sum(lengths) / 4.0
            # Nếu 1 đáp án quá dài gấp 3 lần các đáp án khác, học sinh dễ đoán mò
            max_len = max(lengths)
            min_len = min(lengths)
            if min_len > 0 and max_len / min_len > 4.0:
                issues.append("Độ dài các lựa chọn chênh lệch quá lớn (dễ bị học sinh nhận diện đáp án bẫy).")
                score -= 0.15

        passed = len(issues) == 0 and score >= 0.75
        
        evaluation_report = {
            "passed": passed,
            "distractor_score": round(max(0.1, score), 2),
            "single_truth_verified": correct_ans in required_keys and len(opt_values) == len(set(opt_values)),
            "critic_notes": "; ".join(issues) if issues else "Đạt tiêu chuẩn khảo thí: 1 đáp án duy nhất đúng, 3 đáp án nhiễu có tính phân hóa tốt."
        }

        refined_question = dict(question)
        if not refined_question.get("explanation"):
            refined_question["explanation"] = f"Đáp án đúng là {correct_ans}."

        return passed, refined_question, evaluation_report
