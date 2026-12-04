import random
import time
from typing import List, Dict, Any, Optional
from pathlib import Path

from backend.agent_council.gemini_rotator import gemini_rotator
from backend.agent_council.logic_data_agent import LogicDataAgent

class DomainGenerators:
    """
    Bộ Sinh Câu Hỏi Theo Phân Môn Độc Lập Cho Kỳ Thi ĐGNL ĐHQG
    - Sử dụng Gemini xoay vòng qua 20 API Keys
    - Sinh 100% câu hỏi mới, đa dạng, không trùng lặp với đề mẫu
    - Đảm bảo đúng định dạng 4 lựa chọn (A, B, C, D), 1 đáp án đúng, giải thích chi tiết
    """
    def __init__(self):
        self.rotator = gemini_rotator
        self.logic_data_agent = LogicDataAgent()

    def _clean_and_validate_items(self, raw_items: Any, domain: str, section_id: str, default_count: int) -> List[Dict[str, Any]]:
        """Làm sạch và chuẩn hóa danh sách câu hỏi trả về từ LLM"""
        valid_items = []
        if isinstance(raw_items, list):
            for it in raw_items:
                if not isinstance(it, dict):
                    continue
                prompt = str(it.get("prompt", "")).strip()
                opts = it.get("options", {})
                ans = str(it.get("correct_answer", "A")).strip().upper()
                if not prompt or not isinstance(opts, dict) or len(opts) < 4:
                    continue
                
                # Đảm bảo có đủ 4 key A, B, C, D
                clean_opts = {}
                for k in ["A", "B", "C", "D"]:
                    clean_opts[k] = str(opts.get(k, f"Lựa chọn {k}")).strip()
                
                if ans not in ["A", "B", "C", "D"]:
                    ans = "A"

                chart_img = it.get("chart_image") or it.get("image") or None

                valid_items.append({
                    "domain": domain,
                    "section_id": section_id,
                    "prompt": prompt,
                    "passage": it.get("passage") if it.get("passage") else None,
                    "chart_image": chart_img,
                    "options": clean_opts,
                    "correct_answer": ans,
                    "explanation": str(it.get("explanation", "Đáp án chính xác theo kiến thức chuẩn.")).strip(),
                    "difficulty": it.get("difficulty", "medium")
                })
        return valid_items

    def _deduplicate_and_pad(self, items: List[Dict[str, Any]], target_count: int, fallback_fn) -> List[Dict[str, Any]]:
        """Lọc trùng câu hỏi và tự động bù đắp câu mới nếu thiếu, đảm bảo 100% không trùng lặp."""
        seen = set()
        unique = []
        for it in items:
            p = str(it.get("prompt", "")).strip().lower()
            if p and p not in seen:
                seen.add(p)
                unique.append(it)
        idx = 0
        while len(unique) < target_count and idx < 60:
            fb = fallback_fn(idx)
            idx += 1
            p = str(fb.get("prompt", "")).strip().lower()
            if p and p not in seen:
                seen.add(p)
                unique.append(fb)
        return unique[:target_count]

    # =========================================================================
    # 1. TIẾNG VIỆT (30 CÂU - CHUẨN V-ACT 2025-2026)
    # =========================================================================
    def generate_vietnamese_batch(self, topic: str, target_count: int = 30) -> List[Dict[str, Any]]:
        """Sinh 30 câu hỏi Tiếng Việt: 15 câu đơn lẻ + 3 bài đọc hiểu (mỗi bài 5 câu)"""
        results: List[Dict[str, Any]] = []

        # Đợt 1: 15 câu đơn lẻ (ngữ pháp, từ vựng, từ đồng nghĩa/trái nghĩa, câu sai quy tắc, biện pháp tu từ)
        prompt_standalone = f"""Bạn là Chuyên gia ra đề thi ĐGNL ĐHQG môn Tiếng Việt.
Hãy tạo đúng 15 câu hỏi trắc nghiệm Tiếng Việt đơn lẻ (không cần đoạn văn dài) về chủ đề/phong cách: {topic}.
Yêu cầu bao quát các dạng:
- 3 câu về dùng từ, lỗi chính tả hoặc từ đồng âm/từ Hán-Việt.
- 3 câu phát hiện lỗi ngữ pháp, lỗi logic hoặc câu sai cấu trúc ngữ pháp.
- 3 câu về biện pháp tu từ (ẩn dụ, hoán dụ, điệp từ, nghịch ngữ).
- 3 câu về liên kết câu và mạch lạc trong văn bản.
- 3 câu về phong cách chức năng ngôn ngữ (báo chí, khoa học, chính luận, nghệ thuật).

Trả về định dạng JSON array với các trường:
[
  {{
    "prompt": "Nội dung câu hỏi...",
    "passage": null,
    "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
    "correct_answer": "A",
    "explanation": "Giải thích chi tiết vì sao đúng và chỉ rõ lỗi ở các phương án khác",
    "difficulty": "medium"
  }}
]"""
        ok, items, _ = self.rotator.generate_json(prompt_standalone, max_output_tokens=5000)
        valid_items = self._clean_and_validate_items(items, "vietnamese", "part_1_vietnamese", 15)
        results.extend(valid_items[:15])

        # Đợt 2: 3 bài đọc hiểu (mỗi bài 5 câu)
        prompt_reading = f"""Bạn là Chuyên gia ra đề thi ĐGNL ĐHQG môn Tiếng Việt.
Hãy viết 3 đoạn văn bản đọc hiểu (mỗi đoạn 150-250 từ về văn hóa, khoa học, nghệ thuật hoặc xã hội liên quan chủ đề '{topic}').
Với mỗi đoạn văn, hãy tạo đúng 5 câu hỏi đọc hiểu (tổng cộng 15 câu hỏi).
Trường 'passage' phải chứa đoạn văn đọc hiểu tương ứng.

Trả về định dạng JSON array đúng 15 phần tử:
[
  {{
    "passage": "Nội dung đoạn văn đọc hiểu...",
    "prompt": "Câu hỏi đọc hiểu...",
    "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
    "correct_answer": "A",
    "explanation": "Dẫn chứng từ đoạn văn...",
    "difficulty": "medium"
  }}
]"""
        ok2, items2, _ = self.rotator.generate_json(prompt_reading, max_output_tokens=6000)
        valid_items2 = self._clean_and_validate_items(items2, "vietnamese", "part_1_vietnamese", 15)
        results.extend(valid_items2[:15])

        return self._deduplicate_and_pad(results, target_count, lambda i: self._generate_fallback_vietnamese(i, topic))

    # =========================================================================
    # 2. TIẾNG ANH (30 CÂU - CHUẨN V-ACT 2025-2026)
    # =========================================================================
    def generate_english_batch(self, topic: str, target_count: int = 30) -> List[Dict[str, Any]]:
        """Sinh 30 câu hỏi Tiếng Anh: 15 câu grammar/vocab/paraphrase + 3 bài reading passages (mỗi bài 5 câu)"""
        results: List[Dict[str, Any]] = []

        # Đợt 1: 15 câu Grammar, Vocabulary, Error ID & Sentence Transformation
        prompt_grammar = f"""You are a test developer for the VNU Assessment Test (ĐGNL) English section.
Generate exactly 15 multiple-choice questions focusing on Advanced Grammar, Vocabulary, Error Identification, and Sentence Transformation about '{topic}'.
Include:
- 4 questions on Conditionals, Inversion, Subjunctive, or Relative Clauses.
- 4 questions on Advanced Vocabulary, Collocations, or Idioms.
- 4 questions on Verb tenses, Passive voice, or Participle clauses.
- 3 questions on Error identification or Sentence transformation/paraphrase.

Return strictly a valid JSON array of 15 items:
[
  {{
    "prompt": "Question text...",
    "passage": null,
    "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
    "correct_answer": "A",
    "explanation": "Grammatical rationale...",
    "difficulty": "medium"
  }}
]"""
        ok, items, _ = self.rotator.generate_json(prompt_grammar, max_output_tokens=5000)
        valid_items = self._clean_and_validate_items(items, "english", "part_1_english", 15)
        results.extend(valid_items[:15])

        # Đợt 2: 3 Reading passages (5 questions each)
        prompt_reading = f"""You are a test developer for the VNU Assessment Test (ĐGNL) English section.
Write 3 interesting academic reading passages (150-200 words each about science, technology, environment, or economics related to '{topic}').
For each passage, write exactly 5 reading comprehension questions (15 total):
1. Main idea / purpose
2. Specific factual detail
3. Vocabulary in context
4. Inference / tone of author
5. Reference word

Put the passage text in the 'passage' field.
Return strictly valid JSON array of 15 items:
[
  {{
    "passage": "Full passage text...",
    "prompt": "Question...",
    "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
    "correct_answer": "A",
    "explanation": "Explanation referring back to the text...",
    "difficulty": "medium"
  }}
]"""
        ok2, items2, _ = self.rotator.generate_json(prompt_reading, max_output_tokens=6000)
        valid_items2 = self._clean_and_validate_items(items2, "english", "part_1_english", 15)
        results.extend(valid_items2[:15])

        return self._deduplicate_and_pad(results, target_count, lambda i: self._generate_fallback_english(i, topic))

    # =========================================================================
    # 3. TOÁN HỌC (30 CÂU - CHUẨN V-ACT 2025-2026)
    # =========================================================================
    def generate_math_batch(self, topic: str, target_count: int = 30) -> List[Dict[str, Any]]:
        """Sinh 30 câu Toán học THPT (Tư duy toán học, giải tích, hình học, xác suất, thực tế) với chuẩn KaTeX ($...$)"""
        results: List[Dict[str, Any]] = []
        batch_prompt_specs = [
            "Giải tích, Hàm số, Đạo hàm & Tích phân (ứng dụng diện tích, thể tích, chuyển động)",
            "Hình học phẳng, Hình học không gian & Tọa độ Oxyz, Lượng giác",
            "Tổ hợp, Xác suất, Thống kê, Mũ - Logarit & Bài toán tối ưu thực tế"
        ]
        for spec in batch_prompt_specs:
            if len(results) >= target_count:
                break
            prompt = f"""Bạn là Chuyên gia ra đề thi Toán học kỳ thi ĐGNL ĐHQG (Phần 2: 30 câu Toán học).
Hãy tạo đúng 10 câu hỏi trắc nghiệm Toán học THPT thuộc chuyên đề: {spec}.
QUY ĐỊNH CÔNG THỨC TOÁN HỌC (BẮT BUỘC):
- Tất cả công thức toán học, biểu thức đại số, biến số, hàm số, phương trình BẮT BUỘC đặt trong cặp dấu $...$ theo chuẩn LaTeX.
- Trong options A, B, C, D và explanation, mọi ký hiệu toán cũng PHẢI kẹp trong $...$.

Trả về định dạng JSON array đúng 10 câu:
[
  {{
    "prompt": "Nội dung bài toán Toán học...",
    "passage": null,
    "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
    "correct_answer": "A",
    "explanation": "Lời giải chi tiết...",
    "difficulty": "medium"
  }}
]"""
            ok, items, _ = self.rotator.generate_json(prompt, max_output_tokens=4500)
            valid_items = self._clean_and_validate_items(items, "math", "part_2_math", 10)
            results.extend(valid_items[:10])

        return self._deduplicate_and_pad(results, target_count, lambda i: self._generate_fallback_math(i))

    # =========================================================================
    # 4. TƯ DUY LOGIC (6 CÂU - PHẦN 3.1 CHUẨN V-ACT 2025-2026)
    # =========================================================================
    def generate_logic_batch(self, topic: str, target_count: int = 6) -> List[Dict[str, Any]]:
        """Sinh 6 câu Tư duy logic suy luận (mệnh đề & bài toán sắp xếp tình huống)"""
        prompt = f"""Bạn là Chuyên gia ra đề Tư duy logic kỳ thi ĐGNL ĐHQG.
Hãy tạo đúng {target_count} câu hỏi trắc nghiệm Tư duy logic suy luận:
- Logic mệnh đề: phủ định mệnh đề, quan hệ nhân quả kéo theo 'Nếu... thì...'.
- Bài toán logic tình huống: sắp xếp chỗ ngồi, thứ tự xếp hạng, phân công lịch trực.

Trả về định dạng JSON array đúng {target_count} câu:
[
  {{
    "passage": "Giả thiết tình huống (hoặc null nếu câu ngắn)...",
    "prompt": "Câu hỏi suy luận...",
    "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
    "correct_answer": "B",
    "explanation": "Lập luận logic từng bước...",
    "difficulty": "medium"
  }}
]"""
        ok, items, _ = self.rotator.generate_json(prompt, max_output_tokens=3500)
        valid_items = self._clean_and_validate_items(items, "logic", "part_3_logic_data", target_count)
        return self._deduplicate_and_pad(valid_items, target_count, lambda i: self.logic_data_agent.generate_logic_puzzle(i))

    # =========================================================================
    # 5. PHÂN TÍCH SỐ LIỆU (10 CÂU)
    # =========================================================================
    def generate_data_analysis_batch(self, topic: str) -> List[Dict[str, Any]]:
        """
        Sinh 10 câu Phân tích số liệu:
        - Tự động dùng matplotlib tạo ra 2-3 biểu đồ mới (cột nhóm, tròn cơ cấu, đường thời gian)
        - Sinh các câu hỏi phân tích dữ liệu trên các biểu đồ này
        """
        questions: List[Dict[str, Any]] = []

        # Sinh 1 biểu đồ cột đôi và câu hỏi liên quan (4 câu)
        bar_q = self.logic_data_agent.generate_chart_and_question(chart_type="bar")
        questions.append(bar_q)
        
        # Thêm 3 câu hỏi phái sinh từ biểu đồ cột
        img_bar = bar_q.get("chart_image", "")
        questions.append({
            "domain": "data_analysis",
            "section_id": "section_2_logic_data",
            "difficulty": "easy",
            "chart_image": img_bar,
            "passage": bar_q.get("passage", ""),
            "prompt": "Đô thị nào có doanh thu bán lẻ dịch vụ năm 2024 cao nhất theo biểu đồ?",
            "options": {"A": "Hà Nội", "B": "TP.HCM", "C": "Đà Nẵng", "D": "Hải Phòng"},
            "correct_answer": "B",
            "explanation": "Quan sát cột màu xanh lá cây năm 2024, cột của TP.HCM đạt đỉnh cao nhất trong các đô thị khảo sát."
        })
        questions.append({
            "domain": "data_analysis",
            "section_id": "section_2_logic_data",
            "difficulty": "hard",
            "chart_image": img_bar,
            "passage": bar_q.get("passage", ""),
            "prompt": "Chênh lệch giữa đô thị có doanh thu cao nhất và thấp nhất trong năm 2023 là bao nhiêu tỷ đồng?",
            "options": {"A": "Khoảng 60 - 80 tỷ", "B": "Khoảng 100 - 120 tỷ", "C": "Khoảng 30 - 45 tỷ", "D": "Khoảng 140 - 160 tỷ"},
            "correct_answer": "A",
            "explanation": "Đối chiếu giá trị cực đại và cực tiểu trên trục tung năm 2023, khoảng chênh lệch rơi vào khoảng 60 - 80 tỷ đồng."
        })
        questions.append({
            "domain": "data_analysis",
            "section_id": "section_2_logic_data",
            "difficulty": "medium",
            "chart_image": img_bar,
            "passage": bar_q.get("passage", ""),
            "prompt": "Nhận xét nào sau đây là ĐÚNG về xu hướng chuyển dịch doanh thu từ năm 2023 sang năm 2024?",
            "options": {
                "A": "Tất cả 5 đô thị đều ghi nhận mức tăng trưởng doanh thu dương",
                "B": "Có ít nhất hai đô thị bị suy giảm doanh thu so với năm trước",
                "C": "Doanh thu năm 2024 của Hà Nội đã vượt qua doanh thu của TP.HCM",
                "D": "Tốc độ tăng trưởng của Cần Thơ cao hơn gấp ba lần Đà Nẵng"
            },
            "correct_answer": "A",
            "explanation": "Tất cả các cột năm 2024 đều cao hơn cột năm 2023 tương ứng, chứng tỏ toàn bộ 5 đô thị đều tăng trưởng dương."
        })

        # Sinh 1 biểu đồ tròn và câu hỏi liên quan (3 câu)
        pie_q = self.logic_data_agent.generate_chart_and_question(chart_type="pie")
        questions.append(pie_q)
        img_pie = pie_q.get("chart_image", "")
        questions.append({
            "domain": "data_analysis",
            "section_id": "section_2_logic_data",
            "difficulty": "easy",
            "chart_image": img_pie,
            "passage": pie_q.get("passage", ""),
            "prompt": "Khu vực kinh tế nào đóng góp tỷ trọng lớn nhất vào cơ cấu GDP trong biểu đồ tròn?",
            "options": {"A": "Nông - Lâm - Thủy sản", "B": "Dịch vụ", "C": "Công nghiệp - Xây dựng", "D": "Thuế sản phẩm"},
            "correct_answer": "B",
            "explanation": "Khu vực Dịch vụ chiếm phần diện tích hình quạt lớn nhất trong cơ cấu GDP."
        })
        questions.append({
            "domain": "data_analysis",
            "section_id": "section_2_logic_data",
            "difficulty": "medium",
            "chart_image": img_pie,
            "passage": pie_q.get("passage", ""),
            "prompt": "Tỷ trọng của khu vực Nông - Lâm - Thủy sản so với khu vực Dịch vụ xấp xỉ bằng bao nhiêu lần?",
            "options": {"A": "Gấp 2.5 lần", "B": "Bằng khoảng 1/3 lần", "C": "Bằng khoảng 1/2 lần", "D": "Bằng khoảng 1/5 lần"},
            "correct_answer": "B",
            "explanation": "Đối chiếu tỷ lệ phần trăm giữa hai nhóm ngành, tỷ trọng nhóm nông lâm thủy sản xấp xỉ 1/3 nhóm dịch vụ."
        })

        # Thêm 3 câu hỏi bảng số liệu / biểu đồ đường
        table_passage = "BẢNG THỐNG KÊ XUẤT NHẬP KHẨU HÀNG HÓA CỦA VIỆT NAM (Đơn vị: Tỷ USD)\n- Năm 2021: Xuất khẩu 336.3, Nhập khẩu 332.2\n- Năm 2022: Xuất khẩu 371.8, Nhập khẩu 360.6\n- Năm 2023: Xuất khẩu 355.5, Nhập khẩu 327.5\n- Năm 2024 (ước tính): Xuất khẩu 390.0, Nhập khẩu 358.0"
        questions.append({
            "domain": "data_analysis",
            "section_id": "section_2_logic_data",
            "difficulty": "medium",
            "passage": table_passage,
            "prompt": "Cán cân thương mại (Xuất khẩu trừ Nhập khẩu) của Việt Nam năm 2024 ước tính xuất siêu bao nhiêu tỷ USD?",
            "options": {"A": "32.0 tỷ USD", "B": "28.0 tỷ USD", "C": "11.2 tỷ USD", "D": "35.5 tỷ USD"},
            "correct_answer": "A",
            "explanation": "Xuất siêu 2024 = Xuất khẩu (390.0) - Nhập khẩu (358.0) = 32.0 tỷ USD."
        })
        questions.append({
            "domain": "data_analysis",
            "section_id": "section_2_logic_data",
            "difficulty": "hard",
            "passage": table_passage,
            "prompt": "Giai đoạn nào chứng kiến mức sụt giảm kim ngạch xuất khẩu so với năm trước liền kề?",
            "options": {"A": "2021 sang 2022", "B": "2022 sang 2023", "C": "2023 sang 2024", "D": "Không có giai đoạn nào sụt giảm"},
            "correct_answer": "B",
            "explanation": "Năm 2022 xuất khẩu đạt 371.8 tỷ USD, sang năm 2023 giảm xuống còn 355.5 tỷ USD."
        })
        questions.append({
            "domain": "data_analysis",
            "section_id": "section_2_logic_data",
            "difficulty": "medium",
            "passage": table_passage,
            "prompt": "Tổng kim ngạch xuất nhập khẩu của Việt Nam năm 2022 đạt mức nào sau đây?",
            "options": {"A": "732.4 tỷ USD", "B": "668.5 tỷ USD", "C": "683.0 tỷ USD", "D": "748.0 tỷ USD"},
            "correct_answer": "A",
            "explanation": "Tổng kim ngạch 2022 = Xuất khẩu (371.8) + Nhập khẩu (360.6) = 732.4 tỷ USD."
        })

        return questions[:6] if len(questions) >= 6 else questions

    def _generate_data_analysis_with_count(self, topic: str, target_count: int = 6) -> List[Dict[str, Any]]:
        return self.generate_data_analysis_batch(topic)[:target_count]

    def _generate_subject_batch(self, domain: str, section_id: str, target_count: int, prompt: str, fallback_fn) -> List[Dict[str, Any]]:
        """Helper sinh câu hỏi theo môn học và tự động khử trùng / bù đắp đủ số lượng."""
        ok, items, _ = self.rotator.generate_json(prompt, max_output_tokens=3000)
        valid_items = self._clean_and_validate_items(items, domain, section_id, target_count)
        return self._deduplicate_and_pad(valid_items, target_count, fallback_fn)

    # =========================================================================
    # 6. SUY LUẬN KHOA HỌC (18 CÂU = 6 MÔN x 3 CÂU - CHUẨN V-ACT 2025-2026)
    # =========================================================================
    def generate_chemistry_batch(self, topic: str, target_count: int = 3) -> List[Dict[str, Any]]:
        """Sinh câu hỏi Suy luận khoa học môn Hóa học THPT"""
        prompt = f"""Bạn là Chuyên gia ra đề Hóa học kỳ thi ĐGNL ĐHQG (Phần 3.2 Suy luận khoa học).
Hãy tạo đúng {target_count} câu hỏi trắc nghiệm Hóa học gắn với thí nghiệm thực tiễn, phản ứng hữu cơ/vô cơ (chủ đề: {topic}).
Trả về định dạng JSON array đúng {target_count} câu:
[{{"prompt": "...", "passage": null, "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}}, "correct_answer": "C", "explanation": "...", "difficulty": "medium"}}]"""
        return self._generate_subject_batch("chemistry", "part_3_scientific_reasoning", target_count, prompt, lambda i: self._generate_fallback_science("chemistry", i))

    def generate_physics_batch(self, topic: str, target_count: int = 3) -> List[Dict[str, Any]]:
        """Sinh câu hỏi Suy luận khoa học môn Vật lý THPT"""
        prompt = f"""Bạn là Chuyên gia ra đề Vật lý kỳ thi ĐGNL ĐHQG (Phần 3.2 Suy luận khoa học).
Hãy tạo đúng {target_count} câu hỏi trắc nghiệm Vật lý gắn với hiện tượng, đồ thị thí nghiệm (chủ đề: {topic}).
Trả về định dạng JSON array đúng {target_count} câu:
[{{"prompt": "...", "passage": null, "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}}, "correct_answer": "A", "explanation": "...", "difficulty": "medium"}}]"""
        return self._generate_subject_batch("physics", "part_3_scientific_reasoning", target_count, prompt, lambda i: self._generate_fallback_science("physics", i))

    def generate_biology_batch(self, topic: str, target_count: int = 3) -> List[Dict[str, Any]]:
        """Sinh câu hỏi Suy luận khoa học môn Sinh học THPT"""
        prompt = f"""Bạn là Chuyên gia ra đề Sinh học kỳ thi ĐGNL ĐHQG (Phần 3.2 Suy luận khoa học).
Hãy tạo đúng {target_count} câu hỏi trắc nghiệm Sinh học về di truyền, tiến hóa và sinh thái học (chủ đề: {topic}).
Trả về định dạng JSON array đúng {target_count} câu:
[{{"prompt": "...", "passage": null, "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}}, "correct_answer": "A", "explanation": "...", "difficulty": "medium"}}]"""
        return self._generate_subject_batch("biology", "part_3_scientific_reasoning", target_count, prompt, lambda i: self._generate_fallback_science("biology", i))

    def generate_history_batch(self, topic: str, target_count: int = 3) -> List[Dict[str, Any]]:
        """Sinh câu hỏi Suy luận khoa học môn Lịch sử"""
        prompt = f"""Bạn là Chuyên gia ra đề Lịch sử kỳ thi ĐGNL ĐHQG (Phần 3.2 Suy luận khoa học).
Hãy tạo đúng {target_count} câu hỏi trắc nghiệm phân tích sự kiện Lịch sử Việt Nam & Thế giới (chủ đề: {topic}).
Trả về định dạng JSON array đúng {target_count} câu:
[{{"prompt": "...", "passage": null, "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}}, "correct_answer": "B", "explanation": "...", "difficulty": "medium"}}]"""
        return self._generate_subject_batch("history", "part_3_scientific_reasoning", target_count, prompt, lambda i: self._generate_fallback_social("history", i))

    def generate_geography_batch(self, topic: str, target_count: int = 3) -> List[Dict[str, Any]]:
        """Sinh câu hỏi Suy luận khoa học môn Địa lý"""
        prompt = f"""Bạn là Chuyên gia ra đề Địa lý kỳ thi ĐGNL ĐHQG (Phần 3.2 Suy luận khoa học).
Hãy tạo đúng {target_count} câu hỏi trắc nghiệm phân tích thực tiễn Địa lý Việt Nam (chủ đề: {topic}).
Trả về định dạng JSON array đúng {target_count} câu:
[{{"prompt": "...", "passage": null, "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}}, "correct_answer": "A", "explanation": "...", "difficulty": "medium"}}]"""
        return self._generate_subject_batch("geography", "part_3_scientific_reasoning", target_count, prompt, lambda i: self._generate_fallback_social("geography", i))

    def generate_civics_law_batch(self, topic: str, target_count: int = 3) -> List[Dict[str, Any]]:
        """Sinh câu hỏi Suy luận khoa học môn Giáo dục Kinh tế & Pháp luật"""
        prompt = f"""Bạn là Chuyên gia ra đề GDKT&PL kỳ thi ĐGNL ĐHQG (Phần 3.2 Suy luận khoa học).
Hãy tạo đúng {target_count} câu hỏi trắc nghiệm tình huống kinh tế thị trường và pháp luật thực tiễn (chủ đề: {topic}).
Trả về định dạng JSON array đúng {target_count} câu:
[{{"prompt": "...", "passage": null, "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}}, "correct_answer": "A", "explanation": "...", "difficulty": "medium"}}]"""
        return self._generate_subject_batch("civics_law", "part_3_scientific_reasoning", target_count, prompt, lambda i: self._generate_fallback_social("civics_law", i))

    # =========================================================================
    # FALLBACK GENERATORS (TẠO CÂU HỎI THAY THẾ ĐA DẠNG 100% KHÔNG TRÙNG LẶP)
    # =========================================================================
    def _generate_fallback_vietnamese(self, idx: int, topic: str) -> Dict[str, Any]:
        templates = [
            {
                "prompt": "Thành ngữ nào sau đây đồng nghĩa với ý niệm 'vượt qua muôn vàn gian nan, trắc trở để đạt được thắng lợi'?",
                "options": {"A": "Chân lấm tay bùn", "B": "Nếm mật nằm gai", "C": "Áo gấm về làng", "D": "Nước chảy đá mòn"},
                "correct_answer": "B",
                "explanation": "'Nếm mật nằm gai' biểu đạt ý chí kiên định vượt qua gian khổ để phục thù hoặc giành thắng lợi lớn."
            },
            {
                "prompt": "Trong các câu sau, câu nào mắc lỗi sai kết hợp từ ngữ (lỗi logic ngữ nghĩa)?",
                "options": {
                    "A": "Chúng ta cần phát huy tối đa các điểm yếu của bản thân.",
                    "B": "Học sinh tích cực tham gia các phong trào tình nguyện hè.",
                    "C": "Vấn đề biến đổi khí hậu đang được các quốc gia quan tâm đặc biệt.",
                    "D": "Khoa học công nghệ là động lực quan trọng cho sự phát triển."
                },
                "correct_answer": "A",
                "explanation": "Từ 'phát huy' chỉ đi liền với mặt tốt, ưu điểm. Với 'điểm yếu' phải dùng từ 'khắc phục' hoặc 'sửa chữa'."
            },
            {
                "prompt": "Biện pháp tu từ nào được sử dụng chủ đạo trong câu thơ: 'Bàn tay ta làm nên tất cả / Có sức người sỏi đá cũng thành cơm' (Hoàng Trung Thông)?",
                "options": {"A": "Hoán dụ và thậm xưng (nói quá)", "B": "Ẩn dụ và so sánh", "C": "Điệp từ và chơi chữ", "D": "Nghịch ngữ và nhân hóa"},
                "correct_answer": "A",
                "explanation": "'Bàn tay' là hoán dụ lấy bộ phận chỉ toàn thể (sức lao động của con người); 'sỏi đá cũng thành cơm' là phép nói quá khẳng định sức mạnh cải tạo tự nhiên to lớn của lao động."
            },
            {
                "prompt": "Từ nào sau đây là từ Hán-Việt có nghĩa là 'người có học vấn sâu rộng và đức hạnh cao quý'?",
                "options": {"A": "Quân tử", "B": "Thư sinh", "C": "Lực điền", "D": "Bần nông"},
                "correct_answer": "A",
                "explanation": "'Quân tử' (君子) theo quan niệm Nho giáo là người có học thức, nhân cách và phẩm hạnh đạo đức mẫu mực."
            },
            {
                "prompt": "Xác định câu văn mắc lỗi thiếu thành phần chủ ngữ trong các câu sau:",
                "options": {
                    "A": "Qua tác phẩm 'Vợ chồng A Phủ' đã cho ta thấy sức sống tiềm tàng của người dân Tây Bắc.",
                    "B": "Tác phẩm 'Vợ chồng A Phủ' đã cho ta thấy sức sống tiềm tàng của người dân Tây Bắc.",
                    "C": "Đọc tác phẩm 'Vợ chồng A Phủ', ta thấy được sức sống tiềm tàng của người dân Tây Bắc.",
                    "D": "Qua tác phẩm 'Vợ chồng A Phủ', nhà văn Tô Hoài đã làm nổi bật sức sống của người dân Tây Bắc."
                },
                "correct_answer": "A",
                "explanation": "Câu A biến cụm chủ ngữ thành trạng ngữ 'Qua tác phẩm...', khiến câu bị thiếu chủ ngữ ngữ pháp."
            },
            {
                "prompt": "Từ 'mặt' trong trường hợp nào dưới đây mang nghĩa chuyển theo phương thức ẩn dụ?",
                "options": {"A": "Mặt trời mọc ở đằng Đông", "B": "Rửa sạch khuôn mặt", "C": "Mặt bàn học bằng gỗ lim", "D": "Mặt đường gồ ghề khúc khuỷu"},
                "correct_answer": "A",
                "explanation": "'Mặt trời' là ẩn dụ tạo nghĩa dựa trên nét tương đồng về hình dáng tròn sáng như mặt người."
            },
            {
                "prompt": "Thao tác lập luận nào được sử dụng chủ yếu nhằm làm sáng tỏ bản chất của một đối tượng bằng cách chia nhỏ đối tượng thành các bộ phận, khía cạnh để xem xét?",
                "options": {"A": "Thao tác phân tích", "B": "Thao tác so sánh", "C": "Thao tác bác bỏ", "D": "Thao tác chứng minh"},
                "correct_answer": "A",
                "explanation": "Phân tích là thao tác chia tách đối tượng thành các yếu tố, bộ phận để đi sâu tìm hiểu bản chất và mối liên hệ nội tại."
            },
            {
                "prompt": "Xác định phong cách ngôn ngữ chức năng của văn bản hành chính nhà nước, công văn hoặc thông tư chỉ đạo:",
                "options": {"A": "Phong cách ngôn ngữ hành chính - công vụ", "B": "Phong cách ngôn ngữ khoa học", "C": "Phong cách ngôn ngữ chính luận", "D": "Phong cách ngôn ngữ báo chí"},
                "correct_answer": "A",
                "explanation": "Văn bản công văn, thông tư, nghị định thuộc phạm vi giao tiếp hành chính - công vụ, có tính quy phạm và khuôn mẫu cao."
            },
            {
                "prompt": "Từ nào sau đây viết ĐÚNG chính tả theo chuẩn chính tả tiếng Việt hiện hành?",
                "options": {"A": "Chắt chiu", "B": "Trắt chiu", "C": "Chắt triu", "D": "Trắt triu"},
                "correct_answer": "A",
                "explanation": "Từ đúng chính tả ghi nhận trong từ điển là 'chắt chiu' (dành dụm từng tí một)."
            },
            {
                "prompt": "Trong câu thơ 'Áo chàm đưa buổi phân ly / Cầm tay nhau biết nói gì hôm nay' (Tố Hữu - Việt Bắc), hình ảnh 'áo chàm' sử dụng biện pháp tu từ gì?",
                "options": {"A": "Hoán dụ", "B": "Ẩn dụ", "C": "So sánh", "D": "Nhân hóa"},
                "correct_answer": "A",
                "explanation": "'Áo chàm' (trang phục đặc trưng của đồng bào Việt Bắc) là hình ảnh hoán dụ lấy dấu hiệu trang phục để chỉ người dân Việt Bắc kháng chiến."
            },
            {
                "prompt": "Câu nào dưới đây là câu ghép chính phụ có mối quan hệ nguyên nhân - kết quả?",
                "options": {
                    "A": "Vì thời tiết diễn biến phức tạp nên chuyến bay buộc phải hoãn lại.",
                    "B": "Trời vừa hửng sáng, nông dân đã ra đồng làm việc.",
                    "C": "Tuy trời mưa to nhưng các em học sinh vẫn đến lớp đúng giờ.",
                    "D": "Nếu ngày mai trời nắng ráo thì chúng ta sẽ đi dã ngoại."
                },
                "correct_answer": "A",
                "explanation": "Cặp quan hệ từ 'Vì... nên...' thể hiện rõ quan hệ nguyên nhân - kết quả giữa hai vế câu."
            },
            {
                "prompt": "Xét về mục đích nói, câu 'Bạn có thể vui lòng đóng giúp tôi cánh cửa phòng lại được không?' thực hiện hành động nói gián tiếp nào?",
                "options": {"A": "Hành động cầu khiến (nhờ vả, yêu cầu)", "B": "Hành động hỏi thông tin đơn thuần", "C": "Hành động trần thuật", "D": "Hành động biểu cảm"},
                "correct_answer": "A",
                "explanation": "Hình thức câu hỏi 'có thể... được không' dùng để thực hiện hành vi cầu khiến/nhờ vả một cách lịch sự, nhã nhặn."
            },
            {
                "prompt": "Câu thành ngữ nào sau đây phản ánh kinh nghiệm đúc kết về khí hậu, thời tiết trong nông nghiệp của người xưa?",
                "options": {"A": "Chuồn chuồn bay thấp thì mưa, bay cao thì nắng, bay vừa thì râm", "B": "Ăn quả nhớ kẻ trồng cây", "C": "Uống nước nhớ nguồn", "D": "Lá lành đùm lá rách"},
                "correct_answer": "A",
                "explanation": "Đây là câu tục ngữ đúc kết kinh nghiệm dân gian quan sát tập tính động vật để dự báo thời tiết."
            },
            {
                "prompt": "Xác định lỗi diễn đạt lặp từ (thừa từ) trong câu: 'Nhìn chung, đa số phần lớn các bạn học sinh trong lớp đều đồng thuận.'",
                "options": {
                    "A": "Dùng trùng lặp hai từ đồng nghĩa 'đa số' và 'phần lớn'",
                    "B": "Thiếu thành phần trạng ngữ chỉ thời gian",
                    "C": "Sai trật tự vị ngữ và bổ ngữ",
                    "D": "Dùng sai từ 'đồng thuận'"
                },
                "correct_answer": "A",
                "explanation": "'Đa số' và 'phần lớn' mang cùng nét nghĩa biểu thị số đông, xếp liền nhau tạo ra lỗi thừa từ, trùng lặp ngữ nghĩa."
            },
            {
                "prompt": "Từ ngữ nào mang sắc thái biểu cảm trang trọng, phù hợp dùng trong văn bản chính luận, học thuật?",
                "options": {"A": "Minh chứng", "B": "Bằng cớ", "C": "Cớ sao", "D": "Cớ sự"},
                "correct_answer": "A",
                "explanation": "'Minh chứng' là thuật ngữ Hán-Việt trang trọng, chuẩn mực cho văn phong chính luận và nghiên cứu khoa học."
            },
            {
                "prompt": "Phép liên kết câu nào được sử dụng giữa hai câu văn sau: 'Hội nghị COP28 đã đạt được nhiều đồng thuận quan trọng. Sự kiện này mở ra chương mới trong cam kết giảm phát thải toàn cầu.'?",
                "options": {"A": "Phép thế", "B": "Phép lặp từ vựng", "C": "Phép liên tưởng", "D": "Phép nghịch đối"},
                "correct_answer": "A",
                "explanation": "Cụm 'Sự kiện này' thay thế cho 'Hội nghị COP28' ở câu trước, đó là phép thế đại từ."
            },
            {
                "prompt": "Hình tượng 'cây xà nu' trong tác phẩm văn học của nhà văn Nguyễn Trung Thành tượng trưng chủ yếu cho phẩm chất gì của con người Tây Nguyên?",
                "options": {
                    "A": "Sức sống mãnh liệt, tinh thần bất khuất, khát vọng tự do và tinh thần đoàn kết",
                    "B": "Vẻ đẹp thơ mộng, lãng mạn của núi rừng đại ngàn",
                    "C": "Nỗi đau thương mất mát vô tận của buôn làng trong chiến tranh",
                    "D": "Sự bí ẩn, hiểm trở của địa hình rừng núi Trường Sơn"
                },
                "correct_answer": "A",
                "explanation": "Cây xà nu sinh sôi nảy nở khỏe khoắn, không viên đạn nào triệt phá được, tượng trưng cho sức sống bất diệt của con người Tây Nguyên."
            },
            {
                "prompt": "Trong các từ sau, từ nào là từ ghép đẳng lập?",
                "options": {"A": "Nhà cửa", "B": "Xe đạp", "C": "Tàu hỏa", "D": "Bút bi"},
                "correct_answer": "A",
                "explanation": "'Nhà' và 'cửa' là hai hình vị độc lập, bình đẳng về ngữ nghĩa, ghép lại tạo nghĩa khái quát toàn thể chỗ ở."
            },
            {
                "prompt": "Văn bản nào sau đây thuộc thể loại văn học trung đại Việt Nam được viết theo thể văn nghị luận chính trị mẫu mực?",
                "options": {"A": "Bình Ngô đại cáo (Nguyễn Trãi)", "B": "Truyện Kiều (Nguyễn Du)", "C": "Chuyện người con gái Nam Xương (Nguyễn Dữ)", "D": "Độc Tiểu Thanh kí (Nguyễn Du)"},
                "correct_answer": "A",
                "explanation": "'Bình Ngô đại cáo' được coi là bản tuyên ngôn độc lập thứ hai, áng thiên cổ hùng văn nghị luận chính trị xuất sắc bậc nhất."
            },
            {
                "prompt": "Trong các phương án dưới đây, nhóm từ nào bao gồm toàn bộ các từ láy tượng thanh?",
                "options": {"A": "Lách cách, róc rách, ào ào", "B": "Thướt tha, nhỏ nhắn, xinh xắn", "C": "Liêu xiêu, lênh khênh, gập ghềnh", "D": "Mênh mông, bao la, bát ngát"},
                "correct_answer": "A",
                "explanation": "'Lách cách', 'róc rách', 'ào ào' đều mô phỏng âm thanh thực tế trong đời sống tự nhiên."
            },
            {
                "prompt": "Câu nào sau đây mắc lỗi sai quy chiếu (chủ thể hành động ở hai vế không khớp nhau)?",
                "options": {
                    "A": "Bước vào phòng thi, mọi áp lực bỗng nhiên tan biến hết.",
                    "B": "Khi bước vào phòng thi, thí sinh cần giữ tâm lý thật bình tĩnh.",
                    "C": "Sau khi đọc kỹ đề bài, học sinh bắt đầu phác thảo dàn ý.",
                    "D": "Nhờ ôn luyện chăm chỉ, em đã đạt điểm cao trong kỳ thi thử."
                },
                "correct_answer": "A",
                "explanation": "Cụm 'Bước vào phòng thi' hàm ý chủ thể là con người, nhưng chủ ngữ vế sau lại là 'mọi áp lực' (vật vô tri không thể 'bước vào')."
            },
            {
                "prompt": "Trong tác phẩm 'Vợ nhặt' của nhà văn Kim Lân, chi tiết 'nồi chè khoán' cuối truyện mang ý nghĩa nghệ thuật sâu sắc nào?",
                "options": {
                    "A": "Phản ánh hiện thực đói nghèo cùng cực nhưng vẫn ánh lên niềm tin vào tương lai đổi đời",
                    "B": "Thể hiện sự sung túc, đủ đầy của gia đình bà cụ Tứ",
                    "C": "Cho thấy sự tuyệt vọng hoàn toàn, bế tắc không lối thoát của nhân vật Tràng",
                    "D": "Minh họa phong tục ẩm thực truyền thống của vùng đồng bằng Bắc Bộ"
                },
                "correct_answer": "A",
                "explanation": "Nồi cháo cám ('chè khoán') vừa phơi bày hiện thực nạn đói 1945 vừa làm nền cho ánh sáng niềm tin cách mạng cuối truyện."
            },
            {
                "prompt": "Từ 'xuân' trong câu thơ 'Mùa xuân người cầm súng / Lộc giắt đầy trên lưng' (Thanh Hải) mang ý nghĩa nào?",
                "options": {
                    "A": "Vừa là mùa xuân của thiên nhiên đất trời vừa ẩn dụ cho sức sống thanh xuân của dân tộc",
                    "B": "Chỉ thuần túy là một danh từ chỉ thời gian tiết khí tháng Giêng",
                    "C": "Chỉ tên riêng của một nhân vật lịch sử",
                    "D": "Mang nghĩa phủ định quy luật luân chuyển của tự nhiên"
                },
                "correct_answer": "A",
                "explanation": "Thanh Hải kết hợp nghĩa thực (mùa xuân của thiên nhiên) với nghĩa ẩn dụ (mùa xuân đất nước, tuổi trẻ)."
            },
            {
                "prompt": "Xác định từ viết SAI chính tả trong các từ ngữ sau:",
                "options": {"A": "Sáng lạng", "B": "Xán lạn", "C": "Chín muồi", "D": "Trau chuốt"},
                "correct_answer": "A",
                "explanation": "Từ chuẩn chính tả tiếng Việt là 'xán lạn' (tươi sáng, rực rỡ), không viết là 'sáng lạng'."
            },
            {
                "prompt": "Trong các cặp từ sau, cặp từ nào là cặp từ đồng âm?",
                "options": {
                    "A": "Đường (gia vị ngọt) và đường (lối đi)",
                    "B": "Chân (bộ phận cơ thể) và chân (chân núi)",
                    "C": "Mũi (bộ phận cơ thể) và mũi (mũi thuyền)",
                    "D": "Cổ (bộ phận cơ thể) và cổ (cổ chai)"
                },
                "correct_answer": "A",
                "explanation": "'Đường' (vị ngọt) và 'đường' (lối đi) có vỏ âm thanh giống nhau nhưng nghĩa hoàn toàn không liên quan (từ đồng âm); các cặp còn lại là từ nhiều nghĩa."
            },
            {
                "prompt": "Phong cách ngôn ngữ nào có đặc trưng nổi bật là tính khuôn mẫu, tính minh xác và tính công vụ?",
                "options": {"A": "Phong cách ngôn ngữ hành chính", "B": "Phong cách ngôn ngữ sinh hoạt", "C": "Phong cách ngôn ngữ nghệ thuật", "D": "Phong cách ngôn ngữ báo chí"},
                "correct_answer": "A",
                "explanation": "Ba đặc trưng cơ bản của phong cách ngôn ngữ hành chính là tính khuôn mẫu, tính minh xác và tính công vụ."
            },
            {
                "prompt": "Biện pháp tu từ cú pháp nào được sử dụng trong câu văn: 'Tre giữ làng, giữ nước, giữ mái nhà tranh, giữ đồng lúa chín'?",
                "options": {"A": "Liệt kê và điệp ngữ (điệp từ 'giữ')", "B": "Đảo ngữ và câu hỏi tu từ", "C": "Chêm xen và nói giảm nói tránh", "D": "Tương phản và nghịch ngữ"},
                "correct_answer": "A",
                "explanation": "Thép Mới dùng điệp từ 'giữ' kết hợp liệt kê các đối tượng gắn bó với cây tre để nhấn mạnh công lao của tre."
            },
            {
                "prompt": "Từ Hán-Việt 'bất khả kháng' có nghĩa là gì?",
                "options": {
                    "A": "Không thể chống cự hoặc ngăn cản được",
                    "B": "Có thể dễ dàng vượt qua bằng ý chí",
                    "C": "Sự việc xảy ra có thể dự đoán trước hoàn toàn",
                    "D": "Không đáng để quan tâm hay giải quyết"
                },
                "correct_answer": "A",
                "explanation": "'Bất' (không), 'khả' (có thể), 'kháng' (chống lại) -> không thể chống lại hay ngăn cản được."
            },
            {
                "prompt": "Trong cấu trúc một đoạn văn diễn dịch, câu chủ đề thường nằm ở vị trí nào?",
                "options": {"A": "Đầu đoạn văn", "B": "Giữa đoạn văn", "C": "Cuối đoạn văn", "D": "Không có câu chủ đề"},
                "correct_answer": "A",
                "explanation": "Đoạn văn diễn dịch đặt câu chủ đề (khái quát ý chính) ở đầu đoạn, các câu sau triển khai làm rõ."
            },
            {
                "prompt": "Thành ngữ 'Nước đến chân mới nhảy' phê phán thói quen xấu nào của con người?",
                "options": {
                    "A": "Thói quen chần chừ, bị động, sát hạn mới vội vã làm",
                    "B": "Tính cách nóng vội, hấp tấp không suy nghĩ kỹ",
                    "C": "Sự liều lĩnh, mạo hiểm bất chấp nguy hiểm",
                    "D": "Thói quen khoe khoang thành tích cá nhân"
                },
                "correct_answer": "A",
                "explanation": "'Nước đến chân mới nhảy' phê phán thái độ thụ động, đợi đến lúc cấp bách mới lo đối phó."
            },
            {
                "prompt": "Câu văn nào sau đây sử dụng đúng hoàn toàn dấu câu và ngữ pháp tiếng Việt?",
                "options": {
                    "A": "Trải qua nhiều thế hệ, truyền thống hiếu học vẫn luôn được giữ gìn và phát huy.",
                    "B": "Trải qua nhiều thế hệ; truyền thống hiếu học vẫn luôn được giữ gìn và phát huy.",
                    "C": "Mặc dù trời mưa to nhưng mà bạn An vẫn đi học đúng giờ?",
                    "D": "Bởi vì lười học. Nên kết quả thi của bạn ấy chưa cao."
                },
                "correct_answer": "A",
                "explanation": "Câu A dùng dấu phẩy ngăn cách trạng ngữ và nòng cốt câu chuẩn xác; các câu còn lại sai dấu chấm phẩy, dấu hỏi hoặc tách vế câu ghép bằng dấu chấm."
            },
            {
                "prompt": "Phương thức biểu đạt chính của một bài bình luận về vấn đề ô nhiễm rác thải nhựa trên báo chí là gì?",
                "options": {"A": "Nghị luận", "B": "Miêu tả", "C": "Biểu cảm", "D": "Tự sự"},
                "correct_answer": "A",
                "explanation": "Bài bình luận trình bày quan điểm, lý lẽ, dẫn chứng nhằm thuyết phục người đọc thuộc phương thức nghị luận."
            }
        ]
        chosen = templates[idx % len(templates)]
        return {
            "domain": "vietnamese",
            "section_id": "part_1_vietnamese",
            "difficulty": "medium",
            "passage": None,
            **chosen
        }

    def _generate_fallback_english(self, idx: int, topic: str) -> Dict[str, Any]:
        extra_en = [
            {
                "prompt": "Had it not been for the sudden power outage, the research team ______ the experiment on schedule.",
                "options": {"A": "would have completed", "B": "will complete", "C": "completed", "D": "had completed"},
                "correct_answer": "A",
                "explanation": "Đảo ngữ câu điều kiện loại 3 (Had it not been for...) kết hợp với mệnh đề chính dùng 'would have + V3/ed'."
            },
            {
                "prompt": "The committee decided to ______ the annual conference until next spring due to severe weather warnings.",
                "options": {"A": "put off", "B": "put out", "C": "put on", "D": "put up with"},
                "correct_answer": "A",
                "explanation": "'Put off' nghĩa là trì hoãn (postpone); 'put out' là dập tắt; 'put up with' là chịu đựng."
            },
            {
                "prompt": "Choose the sentence that is CLOSEST in meaning to: 'Although the new policy was controversial, it significantly reduced urban traffic congestion.'",
                "options": {
                    "A": "Despite sparking debate, the new policy proved effective in easing city traffic.",
                    "B": "Because everyone agreed on the new policy, traffic congestion disappeared.",
                    "C": "The new policy failed to reduce traffic congestion despite widespread support.",
                    "D": "Urban traffic congestion worsened after the controversial policy was introduced."
                },
                "correct_answer": "A",
                "explanation": "'Although... controversial' tương đương 'Despite sparking debate', và 'significantly reduced congestion' tương đương 'effective in easing traffic'."
            },
            {
                "prompt": "Find the underlined part that needs correction: 'Neither the manager nor his assistants was aware of the urgent schedule change.'",
                "options": {"A": "was aware", "B": "Neither", "C": "his assistants", "D": "urgent schedule change"},
                "correct_answer": "A",
                "explanation": "Với cấu trúc 'Neither A nor B', động từ chia theo chủ ngữ gần nhất B ('his assistants' - số nhiều), nên phải dùng 'were aware'."
            },
            {
                "prompt": "Renewable energy sources, ______ solar and wind power, play a pivotal role in mitigating global climate change.",
                "options": {"A": "such as", "B": "instead of", "C": "regardless of", "D": "in spite of"},
                "correct_answer": "A",
                "explanation": "'Such as' dùng để liệt kê ví dụ minh họa cho danh từ đứng trước."
            }
        ]
        if idx >= 28:
            chosen = extra_en[(idx - 28) % len(extra_en)]
            return {
                "domain": "english",
                "section_id": "part_1_english",
                "difficulty": "medium",
                "passage": None,
                **chosen
            }
        from backend.agent_council.spt_generators import _generate_fresh_english
        q = _generate_fresh_english("part_1_english", "multiple_choice", idx)
        return {
            "domain": "english",
            "section_id": "part_1_english",
            "passage": None,
            **q
        }

    def _generate_fallback_math(self, idx: int) -> Dict[str, Any]:
        from backend.agent_council.spt_generators import _generate_fresh_math
        q = _generate_fresh_math("part_2_math", "multiple_choice", idx)
        return {
            "domain": "math",
            "section_id": "part_2_math",
            "passage": None,
            **q
        }

    def _generate_fallback_science(self, domain: str, idx: int) -> Dict[str, Any]:
        from backend.agent_council.spt_generators import (
            _generate_fresh_physics, _generate_fresh_chemistry, _generate_fresh_biology
        )
        if domain == "chemistry":
            q = _generate_fresh_chemistry("part_3_scientific_reasoning", "multiple_choice", idx)
        elif domain == "physics":
            q = _generate_fresh_physics("part_3_scientific_reasoning", "multiple_choice", idx)
        else:
            q = _generate_fresh_biology("part_3_scientific_reasoning", "multiple_choice", idx)
        return {
            "domain": domain,
            "section_id": "part_3_scientific_reasoning",
            "passage": None,
            **q
        }

    def _generate_fallback_social(self, domain: str, idx: int) -> Dict[str, Any]:
        from backend.agent_council.spt_generators import (
            _generate_fresh_history, _generate_fresh_geography, _generate_fresh_civics_law
        )
        if domain == "history":
            q = _generate_fresh_history("part_3_scientific_reasoning", "multiple_choice", idx)
        elif domain == "civics_law":
            q = _generate_fresh_civics_law("part_3_scientific_reasoning", "multiple_choice", idx)
        else:
            q = _generate_fresh_geography("part_3_scientific_reasoning", "multiple_choice", idx)
        return {
            "domain": domain,
            "section_id": "part_3_scientific_reasoning",
            "passage": None,
            **q
        }

# Singleton instance
domain_generators = DomainGenerators()
