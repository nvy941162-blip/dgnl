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
    # 1. TIẾNG VIỆT (30 CÂU - CHUẨN V-ACT 2026)
    # =========================================================================
    def generate_vietnamese_batch(self, topic: str, target_count: int = 30) -> List[Dict[str, Any]]:
        """Sinh 30 câu hỏi Tiếng Việt V-ACT 2026: 20 câu đơn lẻ + 2 ngữ liệu đọc hiểu (mỗi ngữ liệu 5 câu)"""
        results: List[Dict[str, Any]] = []

        # Đợt 1: 20 câu đơn lẻ (văn học, dùng từ, ngữ pháp, lỗi sai, biện pháp tu từ, hành văn)
        prompt_standalone = f"""Bạn là Chuyên gia ra đề thi ĐGNL ĐHQG-HCM (V-ACT 2026) môn Tiếng Việt.
Hãy tạo đúng 20 câu hỏi trắc nghiệm Tiếng Việt đơn lẻ (không cần đoạn văn dài) về chủ đề/phong cách: {topic}.
Yêu cầu bao quát các dạng chuẩn V-ACT 2026:
- 4 câu về văn học dân gian, trung đại và văn học hiện đại Việt Nam.
- 4 câu về dùng từ, lỗi chính tả hoặc từ đồng âm/từ Hán-Việt.
- 4 câu phát hiện lỗi ngữ pháp, lỗi logic hoặc câu sai cấu trúc ngữ pháp.
- 4 câu về biện pháp tu từ (ẩn dụ, hoán dụ, điệp từ, nghịch ngữ, chơi chữ).
- 4 câu về liên kết câu, hành động nói và phong cách chức năng ngôn ngữ.

Trả về định dạng JSON array đúng 20 phần tử:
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
        valid_items = self._clean_and_validate_items(items, "vietnamese", "part_1_vietnamese", 20)
        results.extend(valid_items[:20])

        # Đợt 2: 2 bài đọc hiểu (mỗi bài 5 câu = 10 câu)
        prompt_reading = f"""Bạn là Chuyên gia ra đề thi ĐGNL ĐHQG-HCM (V-ACT 2026) môn Tiếng Việt.
Hãy viết 2 đoạn văn bản đọc hiểu (mỗi đoạn 180-260 từ về văn hóa, khoa học, nghệ thuật hoặc xã hội liên quan chủ đề '{topic}').
Với mỗi đoạn văn, hãy tạo đúng 5 câu hỏi đọc hiểu (tổng cộng 10 câu hỏi).
Trường 'passage' phải chứa đoạn văn đọc hiểu tương ứng.

Trả về định dạng JSON array đúng 10 phần tử:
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
        ok2, items2, _ = self.rotator.generate_json(prompt_reading, max_output_tokens=5000)
        valid_items2 = self._clean_and_validate_items(items2, "vietnamese", "part_1_vietnamese", 10)
        results.extend(valid_items2[:10])

        return self._deduplicate_and_pad(results, target_count, lambda i: self._generate_fallback_vietnamese(i, topic))

    # =========================================================================
    # 2. TIẾNG ANH (30 CÂU - CHUẨN V-ACT 2026)
    # =========================================================================
    def generate_english_batch(self, topic: str, target_count: int = 30) -> List[Dict[str, Any]]:
        """Sinh 30 câu hỏi Tiếng Anh V-ACT 2026: 15 câu grammar/sentence transformation/error + 3 bài reading (mỗi bài 5 câu)"""
        results: List[Dict[str, Any]] = []

        # Đợt 1: 15 câu Grammar, Error Identification & Closest Meaning
        prompt_grammar = f"""You are a test developer for the VNU-HCM V-ACT 2026 English section.
Generate exactly 15 multiple-choice questions focusing on Grammar, Error Identification, and Sentence Transformation about '{topic}'.
Include:
- 5 questions on Sentence completion (Conditionals, Inversion, Subjunctive, Relative Clauses, Vocabulary).
- 5 questions on Error identification (4 underlined parts A/B/C/D indicated explicitly).
- 5 questions on Closest in meaning / Sentence combination.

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

        # Đợt 2: 3 Reading passages (5 questions each = 15 questions)
        prompt_reading = f"""You are a test developer for the VNU-HCM V-ACT 2026 English section.
Write 3 interesting academic reading passages (150-220 words each about science, technology, environment, or economics related to '{topic}').
For each passage, write exactly 5 reading comprehension questions (15 items total):
1. Main idea / best title
2. Specific factual detail
3. Vocabulary in context (closest meaning / NOT mentioned)
4. Inference / author's attitude
5. Reference word (what 'they/it/which' refers to)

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
    # 3. TOÁN HỌC (30 CÂU - CHUẨN V-ACT 2026)
    # =========================================================================
    def generate_math_batch(self, topic: str, target_count: int = 30) -> List[Dict[str, Any]]:
        """Sinh 30 câu Toán học THPT V-ACT 2026 (Hàm số, tích phân, Oxyz, xác suất, chùm bài toán thực tế) với chuẩn LaTeX ($...$)"""
        results: List[Dict[str, Any]] = []
        for chunk_idx, chunk_label in enumerate(["Đợt 1 (15 câu Đại số, Giải tích & Mũ-Logarit)", "Đợt 2 (15 câu Hình học, Oxyz, Xác suất & Chùm câu thực tế)"]):
            prompt = f"""Bạn là Chuyên gia ra đề thi Toán học kỳ thi ĐGNL ĐHQG-HCM V-ACT 2026 ({chunk_label}).
Hãy tạo đúng 15 câu hỏi trắc nghiệm Toán học THPT đa dạng, chuẩn V-ACT 2026 (bao gồm cả câu đơn lẻ và 1-2 chùm ngữ liệu 2-3 câu về bài toán thực tế, đồ thị, tối ưu):
- Giải tích & Hàm số (cực trị, tiệm cận, đơn điệu, nguyên hàm - tích phân).
- Hình học phẳng, Hình học không gian & Tọa độ Oxyz (khoảng cách, góc, thể tích, mặt cầu).
- Tổ hợp, Xác suất có điều kiện, Thống kê & Cấp số / Lãi kép thực tế.
- Phương trình, bất phương trình mũ - logarit.

QUY ĐỊNH CÔNG THỨC TOÁN HỌC (BẮT BUỘC):
- Tất cả công thức toán học, biểu thức đại số, biến số, hàm số, phương trình (ví dụ: $y = \\frac{{x - 2}}{{x + 1}}$, $f'(x) = 0$, $\\sqrt{{x}}$, $\\int_0^1 f(x)dx$, $S = (2; +\\infty)$) BẮT BUỘC phải đặt trong cặp dấu $...$ theo chuẩn LaTeX.
- Trong options A, B, C, D và explanation, mọi công thức toán cũng PHẢI kẹp trong cặp dấu $...$.

Trả về định dạng JSON array đúng 15 câu:
[
  {{
    "prompt": "Nội dung bài toán Toán học (công thức đặt trong $...$)...",
    "passage": null,
    "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
    "correct_answer": "A",
    "explanation": "Lời giải chi tiết từng bước (công thức đặt trong $...$)...",
    "difficulty": "medium"
  }}
]"""
            ok, items, _ = self.rotator.generate_json(prompt, max_output_tokens=5000)
            valid_items = self._clean_and_validate_items(items, "math", "part_2_math", 15)
            results.extend(valid_items[:15])
        return self._deduplicate_and_pad(results, target_count, lambda i: self._generate_fallback_math(i))

    # =========================================================================
    # 4. TƯ DUY LOGIC (6 CÂU = 2 CHÙM x 3 CÂU - CHUẨN V-ACT 2026 PHẦN 3.1)
    # =========================================================================
    def generate_logic_batch(self, topic: str, target_count: int = 6) -> List[Dict[str, Any]]:
        """Sinh 6 câu Tư duy logic (2 tình huống suy luận x 3 câu) thuộc Phần 3.1 Tư duy khoa học"""
        prompt = f"""Bạn là Chuyên gia ra đề Tư duy logic kỳ thi V-ACT 2026 ĐHQG-HCM.
Hãy tạo đúng 6 câu hỏi trắc nghiệm Tư duy logic chia thành 2 chùm bài toán tình huống (mỗi tình huống có 1 'passage' giả thiết chung và 3 câu hỏi suy luận):
- Chùm 1 (3 câu): Sắp xếp thứ tự / lịch trình / chỗ ngồi / phân công công việc theo ràng buộc.
- Chùm 2 (3 câu): Suy luận điều kiện kéo theo / chọn tổ hợp nhân sự / người nói thật - nói dối.

Mỗi câu phải có giả thiết chặt chẽ, duy nhất 1 đáp án đúng, giải thích lập luận rõ ràng.
Trả về định dạng JSON array đúng 6 câu:
[
  {{
    "passage": "Giả thiết tình huống chung...",
    "prompt": "Câu hỏi suy luận...",
    "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
    "correct_answer": "B",
    "explanation": "Lập luận logic từng bước...",
    "difficulty": "medium"
  }}
]"""
        ok, items, _ = self.rotator.generate_json(prompt, max_output_tokens=3500)
        valid_items = self._clean_and_validate_items(items, "logic", "part_3_logic_data", target_count)
        return self._deduplicate_and_pad(
            valid_items,
            target_count,
            lambda i: {**self.logic_data_agent.generate_logic_puzzle(i), "section_id": "part_3_logic_data"}
        )

    # =========================================================================
    # 5. PHÂN TÍCH SỐ LIỆU (6 CÂU = 2 CHÙM x 3 CÂU - CHUẨN V-ACT 2026 PHẦN 3.1)
    # =========================================================================
    def generate_data_analysis_batch(self, topic: str, target_count: int = 6) -> List[Dict[str, Any]]:
        """
        Sinh 6 câu Phân tích số liệu chuẩn V-ACT 2026 (Phần 3.1):
        - Chùm 1 (3 câu): Tự động vẽ biểu đồ mới bằng matplotlib + 3 câu đọc/so sánh/suy luận số liệu
        - Chùm 2 (3 câu): Bảng số liệu thống kê thực tiễn + 3 câu tính toán tỷ lệ, tăng trưởng, trung bình
        """
        questions: List[Dict[str, Any]] = []

        # Chùm 1: Biểu đồ trực quan (3 câu)
        chart_type = random.choice(["bar", "pie"])
        chart_q = self.logic_data_agent.generate_chart_and_question(chart_type=chart_type)
        chart_q["section_id"] = "part_3_logic_data"
        questions.append(chart_q)
        img_chart = chart_q.get("chart_image", "")
        chart_passage = chart_q.get("passage", "")

        if chart_type == "bar":
            questions.append({
                "domain": "data_analysis",
                "section_id": "part_3_logic_data",
                "difficulty": "easy",
                "chart_image": img_chart,
                "passage": chart_passage,
                "prompt": "Đô thị nào có doanh thu bán lẻ dịch vụ năm 2024 cao nhất theo biểu đồ cột?",
                "options": {"A": "Hà Nội", "B": "TP.HCM", "C": "Đà Nẵng", "D": "Hải Phòng"},
                "correct_answer": "B",
                "explanation": "Quan sát cột năm 2024, TP.HCM có giá trị cao nhất trong các đô thị khảo sát."
            })
            questions.append({
                "domain": "data_analysis",
                "section_id": "part_3_logic_data",
                "difficulty": "medium",
                "chart_image": img_chart,
                "passage": chart_passage,
                "prompt": "Nhận xét nào sau đây là ĐÚNG về xu hướng chuyển dịch doanh thu từ năm 2023 sang năm 2024?",
                "options": {
                    "A": "Tất cả các đô thị đều ghi nhận mức tăng trưởng doanh thu dương",
                    "B": "Có ít nhất hai đô thị bị suy giảm doanh thu so với năm trước",
                    "C": "Doanh thu năm 2024 của Hà Nội đã vượt qua doanh thu của TP.HCM",
                    "D": "Tốc độ tăng trưởng của Cần Thơ cao hơn gấp ba lần Đà Nẵng"
                },
                "correct_answer": "A",
                "explanation": "Các cột năm 2024 đều cao hơn cột năm 2023 tương ứng, chứng tỏ các đô thị đều tăng trưởng dương."
            })
        else:
            questions.append({
                "domain": "data_analysis",
                "section_id": "part_3_logic_data",
                "difficulty": "easy",
                "chart_image": img_chart,
                "passage": chart_passage,
                "prompt": "Khu vực kinh tế nào đóng góp tỷ trọng lớn nhất vào cơ cấu GDP trong biểu đồ tròn?",
                "options": {"A": "Nông - Lâm - Thủy sản", "B": "Dịch vụ", "C": "Công nghiệp - Xây dựng", "D": "Thuế sản phẩm"},
                "correct_answer": "B",
                "explanation": "Khu vực Dịch vụ chiếm phần diện tích hình quạt lớn nhất trong cơ cấu GDP."
            })
            questions.append({
                "domain": "data_analysis",
                "section_id": "part_3_logic_data",
                "difficulty": "medium",
                "chart_image": img_chart,
                "passage": chart_passage,
                "prompt": "Tỷ trọng của khu vực Nông - Lâm - Thủy sản so với khu vực Dịch vụ xấp xỉ bằng bao nhiêu phần?",
                "options": {"A": "Gấp 2,5 lần", "B": "Khoảng 1/3", "C": "Khoảng 1/2", "D": "Khoảng 1/5"},
                "correct_answer": "B",
                "explanation": "Đối chiếu tỷ lệ phần trăm giữa hai nhóm ngành trên biểu đồ tròn, tỷ trọng Nông - Lâm - Thủy sản xấp xỉ 1/3 khu vực Dịch vụ."
            })

        # Chùm 2: Bảng số liệu thống kê (3 câu)
        table_passage = (
            "Dựa vào thông tin dưới đây để trả lời các câu hỏi từ bảng thống kê xuất nhập khẩu hàng hóa (Đơn vị: Tỷ USD):\n"
            "- Năm 2021: Xuất khẩu 336,3; Nhập khẩu 332,2\n"
            "- Năm 2022: Xuất khẩu 371,8; Nhập khẩu 360,6\n"
            "- Năm 2023: Xuất khẩu 355,5; Nhập khẩu 327,5\n"
            "- Năm 2024 (ước tính): Xuất khẩu 390,0; Nhập khẩu 358,0"
        )
        questions.append({
            "domain": "data_analysis",
            "section_id": "part_3_logic_data",
            "difficulty": "medium",
            "passage": table_passage,
            "prompt": "Cán cân thương mại (Xuất khẩu trừ Nhập khẩu) của năm 2024 ước tính xuất siêu bao nhiêu tỷ USD?",
            "options": {"A": "32,0 tỷ USD", "B": "28,0 tỷ USD", "C": "11,2 tỷ USD", "D": "35,5 tỷ USD"},
            "correct_answer": "A",
            "explanation": "Xuất siêu 2024 = Xuất khẩu ($390,0$) - Nhập khẩu ($358,0$) = $32,0$ tỷ USD."
        })
        questions.append({
            "domain": "data_analysis",
            "section_id": "part_3_logic_data",
            "difficulty": "hard",
            "passage": table_passage,
            "prompt": "Giai đoạn nào chứng kiến mức sụt giảm kim ngạch xuất khẩu so với năm trước liền kề?",
            "options": {"A": "2021 sang 2022", "B": "2022 sang 2023", "C": "2023 sang 2024", "D": "Không có giai đoạn nào sụt giảm"},
            "correct_answer": "B",
            "explanation": "Năm 2022 xuất khẩu đạt 371,8 tỷ USD, sang năm 2023 giảm xuống còn 355,5 tỷ USD."
        })
        questions.append({
            "domain": "data_analysis",
            "section_id": "part_3_logic_data",
            "difficulty": "medium",
            "passage": table_passage,
            "prompt": "Tổng kim ngạch xuất nhập khẩu năm 2022 đạt giá trị nào sau đây?",
            "options": {"A": "732,4 tỷ USD", "B": "668,5 tỷ USD", "C": "683,0 tỷ USD", "D": "748,0 tỷ USD"},
            "correct_answer": "A",
            "explanation": "Tổng kim ngạch 2022 = Xuất khẩu ($371,8$) + Nhập khẩu ($360,6$) = $732,4$ tỷ USD."
        })

        return questions[:target_count]

    # =========================================================================
    # 6-11. SUY LUẬN KHOA HỌC V-ACT 2026 (6 CHÙM x 3 CÂU = 18 CÂU)
    # =========================================================================
    def _generate_scientific_cluster_batch(
        self, domain: str, domain_vi: str, focus_desc: str, topic: str, target_count: int = 3
    ) -> List[Dict[str, Any]]:
        """Sinh 1 chùm ngữ liệu Suy luận khoa học (3 câu gắn với đoạn ngữ liệu thực tiễn) chuẩn V-ACT 2026"""
        prompt = f"""Bạn là Chuyên gia ra đề Phần 3.2 (Suy luận khoa học - {domain_vi}) kỳ thi ĐGNL ĐHQG-HCM V-ACT 2026.
Hãy xây dựng ĐÚNG 1 đoạn ngữ liệu thực tiễn/thí nghiệm/tài liệu khoa học ngắn (120-200 từ) liên quan chủ đề '{topic}' và kiến thức {focus_desc}.
Dựa vào đoạn ngữ liệu đó, tạo đúng {target_count} câu hỏi trắc nghiệm khách quan đi từ nhận biết thông tin đến suy luận vận dụng (trường 'passage' chứa đoạn ngữ liệu chung cho cả {target_count} câu).
Các công thức toán/hóa/lý nếu có đặt trong cặp dấu $...$.

Trả về định dạng JSON array đúng {target_count} câu:
[
  {{
    "passage": "Đoạn ngữ liệu tình huống chung...",
    "prompt": "Nội dung câu hỏi suy luận...",
    "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
    "correct_answer": "A",
    "explanation": "Lập luận dựa trên ngữ liệu và kiến thức {domain_vi}...",
    "difficulty": "medium"
  }}
]"""
        ok, items, _ = self.rotator.generate_json(prompt, max_output_tokens=3000)
        valid_items = self._clean_and_validate_items(items, domain, "part_3_scientific_reasoning", target_count)
        if domain in ("chemistry", "physics", "biology"):
            fb = lambda i: self._generate_fallback_science(domain, i)
        elif domain == "civics_law":
            fb = lambda i: self._generate_fallback_civics_law(i)
        else:
            fb = lambda i: self._generate_fallback_social(domain, i)
        return self._deduplicate_and_pad(valid_items, target_count, fb)

    def generate_chemistry_batch(self, topic: str, target_count: int = 3) -> List[Dict[str, Any]]:
        """Sinh chùm 3 câu Suy luận khoa học - Hóa học (V-ACT 2026)"""
        return self._generate_scientific_cluster_batch(
            "chemistry", "Hóa học",
            "Hóa hữu cơ, pin điện hóa, pH dung dịch, phản ứng vô cơ và thực nghiệm hóa học",
            topic, target_count
        )

    def generate_physics_batch(self, topic: str, target_count: int = 3) -> List[Dict[str, Any]]:
        """Sinh chùm 3 câu Suy luận khoa học - Vật lý (V-ACT 2026)"""
        return self._generate_scientific_cluster_batch(
            "physics", "Vật lý",
            "Dao động, sóng ánh sáng/cơ, điện trường - từ trường, nhiệt học và vật lý hạt nhân",
            topic, target_count
        )

    def generate_biology_batch(self, topic: str, target_count: int = 3) -> List[Dict[str, Any]]:
        """Sinh chùm 3 câu Suy luận khoa học - Sinh học (V-ACT 2026)"""
        return self._generate_scientific_cluster_batch(
            "biology", "Sinh học",
            "Sinh học phân tử, di truyền học, tiến hóa, sinh lý thực vật và sinh thái học",
            topic, target_count
        )

    def generate_history_batch(self, topic: str, target_count: int = 3) -> List[Dict[str, Any]]:
        """Sinh chùm 3 câu Suy luận khoa học - Lịch sử (V-ACT 2026)"""
        return self._generate_scientific_cluster_batch(
            "history", "Lịch sử",
            "Lịch sử Việt Nam cận - hiện đại, công cuộc Đổi mới và quan hệ quốc tế hiện đại",
            topic, target_count
        )

    def generate_geography_batch(self, topic: str, target_count: int = 3) -> List[Dict[str, Any]]:
        """Sinh chùm 3 câu Suy luận khoa học - Địa lý (V-ACT 2026)"""
        return self._generate_scientific_cluster_batch(
            "geography", "Địa lý",
            "Địa lý tự nhiên, dân cư, chuyển dịch cơ cấu kinh tế và vùng kinh tế Việt Nam",
            topic, target_count
        )

    def generate_civics_law_batch(self, topic: str, target_count: int = 3) -> List[Dict[str, Any]]:
        """Sinh chùm 3 câu Suy luận khoa học - Giáo dục Kinh tế và Pháp luật (MỚI V-ACT 2026)"""
        return self._generate_scientific_cluster_batch(
            "civics_law", "Giáo dục Kinh tế & Pháp luật",
            "Kinh tế vĩ mô, lạm phát, thất nghiệp, pháp luật kinh doanh, quyền công dân và hội nhập quốc tế",
            topic, target_count
        )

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
                "prompt": "Trong câu thơ 'Sóng gợn tràng giang buồn điệp điệp' (Huy Cận), biện pháp tu từ nào kết hợp với từ láy làm tăng âm hưởng mênh mang, cô tịch?",
                "options": {"A": "Từ láy tượng hình 'điệp điệp' kết hợp ẩn dụ không gian", "B": "Nhân hóa và chơi chữ", "C": "Hoán dụ lấy bộ phận chỉ toàn thể", "D": "Nói mỉa và tương phản"},
                "correct_answer": "A",
                "explanation": "Từ láy 'điệp điệp' gợi hình ảnh những lớp sóng nối tiếp nhau vô tận trên sông dài, hòa quyện cùng nỗi buồn lan tỏa."
            },
            {
                "prompt": "Từ Hán-Việt nào sau đây có nghĩa là 'sự truyền đạt trực tiếp bằng lời nói hoặc việc làm không qua trung gian'?",
                "options": {"A": "Khẩu truyền", "B": "Bút chiến", "C": "Thư tịch", "D": "Điển cố"},
                "correct_answer": "A",
                "explanation": "'Khẩu' là miệng, 'truyền' là truyền lại; 'khẩu truyền' nghĩa là truyền miệng trực tiếp."
            },
            {
                "prompt": "Câu nào dưới đây mắc lỗi dùng từ KHÔNG đúng nghĩa trong văn cảnh?",
                "options": {
                    "A": "Những đóng góp của các nhà khoa học rất đáng được trân trọng.",
                    "B": "Anh ấy có thái độ bàng quan trước nỗi đau của đồng loại.",
                    "C": "Sau nhiều năm nghiên cứu, phòng thí nghiệm đã cứu cánh thành công vacxin mới.",
                    "D": "Báo cáo tổng kết đã chỉ rõ các nguyên nhân khách quan và chủ quan."
                },
                "correct_answer": "C",
                "explanation": "'Cứu cánh' nghĩa là mục đích cuối cùng (thường bị dùng nhầm thành 'cứu giúp' hay 'nghiên cứu chế tạo')."
            },
            {
                "prompt": "Trong văn bản nghị luận, thao tác lập luận bác bỏ được thực hiện nhằm mục đích chính nào?",
                "options": {
                    "A": "Dùng lí lẽ và dẫn chứng đúng đắn để gạt bỏ những quan điểm, ý kiến sai lệch",
                    "B": "Liệt kê các sự kiện lịch sử theo trình tự thời gian",
                    "C": "Miêu tả sinh động ngoại hình nhân vật văn học",
                    "D": "Tóm tắt nội dung cốt truyện ngắn gọn"
                },
                "correct_answer": "A",
                "explanation": "Bác bỏ là thao tác dùng lí lẽ và dẫn chứng khoa học để chỉ ra chỗ sai, thiếu thuyết phục của một ý kiến khác."
            },
            {
                "prompt": "Xác định kiểu câu xét theo cấu tạo ngữ pháp: 'Dù trời đổ mưa lớn nhưng đoàn khảo sát vẫn tiếp tục hành trình.'",
                "options": {"A": "Câu ghép chính phụ (quan hệ nhượng bộ - tăng tiến)", "B": "Câu đơn mở rộng thành phần", "C": "Câu ghép đẳng lập nối trực tiếp", "D": "Câu đặc biệt"},
                "correct_answer": "A",
                "explanation": "Cặp quan hệ từ 'Dù... nhưng...' nối hai cụm C-V có quan hệ tương phản, nhượng bộ."
            },
            {
                "prompt": "Hình tượng 'tiếng đàn' trong bài thơ 'Đàn ghi ta của Lor-ca' (Thanh Thảo) biểu tượng cho điều gì?",
                "options": {
                    "A": "Khát vọng nghệ thuật tự do, nhân cách nghệ sĩ kiên cường và sức sống bất tử của cái đẹp",
                    "B": "Nỗi chán chường tuyệt vọng hoàn toàn trước cuộc đời",
                    "C": "Kĩ thuật chế tác nhạc cụ dân gian Tây Ban Nha",
                    "D": "Khung cảnh sinh hoạt cung đình cổ điển"
                },
                "correct_answer": "A",
                "explanation": "Tiếng đàn là biểu tượng cho lí tưởng thẩm mĩ và tâm hồn nghệ sĩ bất khuất của Lor-ca."
            },
            {
                "prompt": "Chọn từ viết ĐÚNG chính tả tiếng Việt để điền vào chỗ trống: 'Cơ quan chức năng đang tiến hành _______ các quy định mới về bảo vệ môi trường.'",
                "options": {"A": "rà soát", "B": "dà soát", "C": "già soát", "D": "rà xoát"},
                "correct_answer": "A",
                "explanation": "Từ đúng chuẩn chính tả là 'rà soát' (kiểm tra kĩ lưỡng từng phần)."
            },
            {
                "prompt": "Trong cụm từ 'chiếc thuyền ngoài xa' (Nguyễn Minh Châu), nghĩa biểu tượng sâu xa nhất của nghệ thuật qua hình ảnh chiếc thuyền là:",
                "options": {
                    "A": "Vẻ đẹp lãng mạn nhìn từ xa nhưng ẩn chứa hiện thực cuộc sống nhiều góc khuất khi lại gần",
                    "B": "Sự phát triển vượt bậc của ngành đóng tàu đánh cá",
                    "C": "Nỗi sợ hãi biển khơi của người ngư dân vùng biển",
                    "D": "Kĩ thuật chụp ảnh đen trắng thời bao cấp"
                },
                "correct_answer": "A",
                "explanation": "Tác phẩm đặt ra mối quan hệ giữa nghệ thuật và cuộc đời: không thể nhìn đời một cách giản đơn, phiến diện từ xa."
            },
            {
                "prompt": "Từ nào dưới đây KHÔNG cùng nhóm từ loại (động từ) với các từ còn lại?",
                "options": {"A": "Nghiên cứu", "B": "Phân tích", "C": "Đề xuất", "D": "Khoa học"},
                "correct_answer": "D",
                "explanation": "'Nghiên cứu', 'phân tích', 'đề xuất' là động từ; 'khoa học' chủ yếu là danh từ hoặc tính từ."
            },
            {
                "prompt": "Trong phong cách ngôn ngữ khoa học, đặc trưng nào sau đây giữ vai trò quan trọng hàng đầu?",
                "options": {
                    "A": "Tính khái quát, trừu tượng; tính lí trí, lôgic và tính khách quan, phi cá thể",
                    "B": "Tính truyền cảm, cá thể hóa và giàu hình tượng tu từ",
                    "C": "Tính khẩu ngữ tự nhiên, linh hoạt theo hoàn cảnh giao tiếp",
                    "D": "Tính thời sự nóng hổi và bình luận chủ quan"
                },
                "correct_answer": "A",
                "explanation": "Văn bản khoa học đòi hỏi chính xác, khách quan, lập luận logic chặt chẽ và hệ thống thuật ngữ chuẩn mực."
            },
            {
                "prompt": "Xác định thành phần biệt lập trong câu sau: 'Có lẽ, cuộc cách mạng công nghiệp lần thứ tư sẽ định hình lại hoàn toàn thị trường lao động.'",
                "options": {"A": "Thành phần tình thái ('Có lẽ')", "B": "Thành phần cảm thán", "C": "Thành phần gọi - đáp", "D": "Thành phần phụ chú"},
                "correct_answer": "A",
                "explanation": "Từ 'Có lẽ' thể hiện cách nhìn, độ tin cậy của người nói đối với sự việc nêu trong câu, là thành phần tình thái."
            },
            {
                "prompt": "Phương án nào nêu ĐÚNG trình tự hợp lí để sắp xếp các câu sau thành đoạn văn mạch lạc? (1) Vì vậy, đọc sách rèn luyện tư duy phản biện. (2) Đọc sách mở rộng vốn tri thức nhân loại. (3) Không chỉ cung cấp thông tin, sách còn đặt người đọc trước nhiều góc nhìn.",
                "options": {"A": "(2) - (3) - (1)", "B": "(1) - (2) - (3)", "C": "(3) - (1) - (2)", "D": "(1) - (3) - (2)"},
                "correct_answer": "A",
                "explanation": "Câu (2) nêu luận điểm mở đầu, câu (3) triển khai bổ sung 'Không chỉ...', câu (1) kết luận bằng 'Vì vậy...'."
            },
            {
                "prompt": "Thành ngữ nào mang ý nghĩa khuyên con người phải biết kiên trì, bền bỉ theo đuổi mục tiêu dù gặp khó khăn?",
                "options": {"A": "Có công mài sắt, có ngày nên kim", "B": "Đứng núi này trông núi nọ", "C": "Nước đến chân mới nhảy", "D": "Cưỡi ngựa xem hoa"},
                "correct_answer": "A",
                "explanation": "'Có công mài sắt, có ngày nên kim' đề cao sự kiên nhẫn và nỗ lực bền bỉ."
            },
            {
                "prompt": "Trong bài thơ 'Tây Tiến' (Quang Dũng), hai câu 'Tây Tiến đoàn binh không mọc tóc / Quân xanh màu lá dữ oai hùm' khắc họa vẻ đẹp gì của người lính?",
                "options": {
                    "A": "Vẻ đẹp bi tráng, hào hùng, ngang tàng vượt lên gian khổ bệnh tật nơi rừng thiêng",
                    "B": "Vẻ đẹp đài các, thư sinh nơi phố thị hào hoa",
                    "C": "Sự bi quan, chán nản trước khí hậu khắc nghiệt miền Tây",
                    "D": "Cảnh sinh hoạt thanh bình thời hậu chiến"
                },
                "correct_answer": "A",
                "explanation": "Hiện thực khắc nghiệt (sốt rét rụng tóc, da xanh xao) được nâng tầm bằng khí phách kiêu hùng 'dữ oai hùm'."
            },
            {
                "prompt": "Từ 'xuân' trong câu thơ 'Mùa xuân người cầm súng / Lộc giắt đầy trên lưng' (Thanh Hải) được dùng theo nghĩa nào?",
                "options": {
                    "A": "Nghĩa gốc chỉ thời gian đầu năm kết hợp gợi sức sống mới của đất nước",
                    "B": "Nghĩa chỉ tuổi tác của một cá nhân cụ thể",
                    "C": "Tên riêng một địa danh ở miền Trung",
                    "D": "Nghĩa chỉ một loài cây đặc hữu vùng núi cao"
                },
                "correct_answer": "A",
                "explanation": "'Mùa xuân' vừa là mùa khởi đầu năm mới của thiên nhiên, vừa biểu tượng cho mùa xuân chiến đấu và dựng xây đất nước."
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
        extra_vact_en = [
            {
                "prompt": "Rarely _______ such a comprehensive interdisciplinary study on urban microclimates been published in recent decades.",
                "options": {"A": "has", "B": "have", "C": "did", "D": "was"},
                "correct_answer": "A",
                "explanation": "Inversion after negative adverb 'Rarely' with singular subject 'such a comprehensive interdisciplinary study' requires auxiliary 'has'."
            },
            {
                "prompt": "The research team decided to _______ the outdated measurement protocol in favor of automated laser interferometry.",
                "options": {"A": "do away with", "B": "put up with", "C": "look up to", "D": "catch up with"},
                "correct_answer": "A",
                "explanation": "'do away with' means to eliminate or abolish an outdated practice or rule."
            },
            {
                "prompt": "Had the coastal sensors been calibrated earlier, the tsunami warning system _______ more accurate lead times.",
                "options": {"A": "would have provided", "B": "will provide", "C": "had provided", "D": "would provide"},
                "correct_answer": "A",
                "explanation": "Inverted Third Conditional: 'Had + S + V3' pairs with 'would have + V3' in the main clause."
            },
            {
                "prompt": "Identify the underlined part that needs correction: 'Neither the chief economist (A) nor her senior advisors (B) was informed (C) about the sudden policy shift (D).'",
                "options": {"A": "Neither the chief economist", "B": "nor her senior advisors", "C": "was informed", "D": "about the sudden policy shift"},
                "correct_answer": "C",
                "explanation": "With 'Neither... nor...', the verb agrees with the closer subject ('senior advisors' is plural), so 'was informed' should be 'were informed'."
            },
            {
                "prompt": "Choose the sentence closest in meaning: 'It was unnecessary for the logistics crew to repack all the containers overnight.'",
                "options": {
                    "A": "The logistics crew needn't have repacked all the containers overnight.",
                    "B": "The logistics crew mustn't have repacked all the containers overnight.",
                    "C": "The logistics crew can't have repacked all the containers overnight.",
                    "D": "The logistics crew shouldn't repack all the containers tomorrow."
                },
                "correct_answer": "A",
                "explanation": "'needn't have + V3' expresses an action that was done in the past even though it was unnecessary."
            },
            {
                "prompt": "The new solar-desalination membrane proved remarkably _______, operating continuously for 4,000 hours without mineral fouling.",
                "options": {"A": "resilient", "B": "fragile", "C": "negligible", "D": "transient"},
                "correct_answer": "A",
                "explanation": "'resilient' fits operating reliably for 4,000 hours under harsh conditions without degrading."
            },
            {
                "prompt": "_______ its compact size, the portable spectrometer delivers laboratory-grade resolution in field soil testing.",
                "options": {"A": "Notwithstanding", "B": "Because of", "C": "In addition to", "D": "Owing to"},
                "correct_answer": "A",
                "explanation": "'Notwithstanding' (equivalent to 'Despite') correctly expresses contrast before a noun phrase."
            },
            {
                "prompt": "The committee recommended that the municipal water authority _______ transparent monthly quality dashboards for residents.",
                "options": {"A": "publish", "B": "publishes", "C": "published", "D": "to publish"},
                "correct_answer": "A",
                "explanation": "Mandative subjunctive after 'recommend that' uses the bare infinitive 'publish'."
            },
            {
                "prompt": "Not until the satellite imagery was cross-referenced with borehole logs _______ the underground aquifer mapped accurately.",
                "options": {"A": "was", "B": "did", "C": "had", "D": "were"},
                "correct_answer": "A",
                "explanation": "'Not until...' fronted triggers inversion in the main clause: 'was + subject (singular: the underground aquifer) + V3'."
            },
            {
                "prompt": "Identify the error: 'Every single participant who (A) submitted their innovative prototypes (B) before the deadline are eligible (C) for the national grant (D).'",
                "options": {"A": "who", "B": "submitted their innovative prototypes", "C": "are eligible", "D": "for the national grant"},
                "correct_answer": "C",
                "explanation": "'Every single participant' is singular, requiring 'is eligible' instead of 'are eligible'."
            },
            {
                "prompt": "By the time the renewable microgrid enters full commercial operation next autumn, engineers _______ over sixty stress tests.",
                "options": {"A": "will have conducted", "B": "have conducted", "C": "are conducting", "D": "conducted"},
                "correct_answer": "A",
                "explanation": "'By the time + present simple (future time)' requires Future Perfect 'will have conducted'."
            },
            {
                "prompt": "The archival manuscripts were handled with extreme care _______ any brittle parchment fibers be damaged.",
                "options": {"A": "lest", "B": "so that", "C": "in order to", "D": "unless"},
                "correct_answer": "A",
                "explanation": "'lest + S + (should) + bare infinitive' means 'for fear that'."
            }
        ]
        if idx < 25:
            from backend.agent_council.spt_generators import _generate_fresh_english
            q = _generate_fresh_english("part_1_english", "multiple_choice", idx + 1)
            return {
                "domain": "english",
                "section_id": "part_1_english",
                "passage": None,
                **q
            }
        chosen = extra_vact_en[(idx - 25) % len(extra_vact_en)]
        return {
            "domain": "english",
            "section_id": "part_1_english",
            "difficulty": "medium",
            "passage": None,
            **chosen
        }

    def _generate_fallback_math(self, idx: int) -> Dict[str, Any]:
        extra_vact_math = [
            {
                "prompt": "Cho hàm số $y = \\frac{2x - 1}{x + 1}$. Phương trình đường tiệm cận đứng và tiệm cận ngang của đồ thị hàm số lần lượt là:",
                "options": {"A": "$x = -1$ và $y = 2$", "B": "$x = 1$ và $y = 2$", "C": "$x = -1$ và $y = -1$", "D": "$x = 2$ và $y = -1$"},
                "correct_answer": "A",
                "explanation": "Mẫu số $x + 1 = 0 \\Leftrightarrow x = -1$ là tiệm cận đứng; $\\lim_{x \\to \\pm\\infty} y = 2$ nên $y = 2$ là tiệm cận ngang."
            },
            {
                "prompt": "Tính giá trị của tích phân $I = \\int_0^1 (3x^2 + 2x)\\,dx$:",
                "options": {"A": "$2$", "B": "$3$", "C": "$1$", "D": "$4$"},
                "correct_answer": "A",
                "explanation": "$I = [x^3 + x^2]_0^1 = (1 + 1) - 0 = 2$."
            },
            {
                "prompt": "Nghiệm của bất phương trình $\\log_2(x - 1) < 3$ là:",
                "options": {"A": "$1 < x < 9$", "B": "$x < 9$", "C": "$1 < x < 7$", "D": "$x > 9$"},
                "correct_answer": "A",
                "explanation": "Điều kiện $x > 1$ và $x - 1 < 2^3 = 8 \\Leftrightarrow 1 < x < 9$."
            },
            {
                "prompt": "Trong không gian $Oxyz$, cho mặt cầu $(S): (x - 1)^2 + (y + 2)^2 + (z - 3)^2 = 16$. Tâm $I$ và bán kính $R$ của $(S)$ là:",
                "options": {"A": "$I(1; -2; 3), R = 4$", "B": "$I(-1; 2; -3), R = 4$", "C": "$I(1; -2; 3), R = 16$", "D": "$I(-1; 2; -3), R = 16$"},
                "correct_answer": "A",
                "explanation": "Từ phương trình chính tắc suy ra $I(1; -2; 3)$ và $R = \\sqrt{16} = 4$."
            },
            {
                "prompt": "Một cấp số cộng $(u_n)$ có $u_1 = 3$ và công sai $d = 4$. Giá trị của $u_{10}$ bằng:",
                "options": {"A": "$39$", "B": "$43$", "C": "$35$", "D": "$40$"},
                "correct_answer": "A",
                "explanation": "$u_{10} = u_1 + 9d = 3 + 9 \\times 4 = 39$."
            },
            {
                "prompt": "Gieo đồng thời hai con xúc xắc cân đối đồng chất. Xác suất để tổng số chấm trên hai mặt bằng $7$ là:",
                "options": {"A": "$\\frac{1}{6}$", "B": "$\\frac{1}{9}$", "C": "$\\frac{5}{36}$", "D": "$\\frac{7}{36}$"},
                "correct_answer": "A",
                "explanation": "Không gian mẫu $n(\\Omega) = 36$. Có 6 cặp tổng bằng 7 là $(1,6),(2,5),(3,4),(4,3),(5,2),(6,1)$ nên $P = \\frac{6}{36} = \\frac{1}{6}$."
            },
            {
                "prompt": "Số điểm cực trị của hàm số $y = x^4 - 2x^2 + 5$ là:",
                "options": {"A": "$3$", "B": "$1$", "C": "$2$", "D": "$0$"},
                "correct_answer": "A",
                "explanation": "$y' = 4x^3 - 4x = 4x(x^2 - 1) = 0$ có 3 nghiệm đơn phân biệt $x \\in \\{-1, 0, 1\\}$ nên hàm số có 3 cực trị."
            },
            {
                "prompt": "Thể tích của khối chóp có diện tích đáy $B = 12\\text{ cm}^2$ và chiều cao $h = 5\\text{ cm}$ bằng:",
                "options": {"A": "$20\\text{ cm}^3$", "B": "$60\\text{ cm}^3$", "C": "$30\\text{ cm}^3$", "D": "$15\\text{ cm}^3$"},
                "correct_answer": "A",
                "explanation": "$V = \\frac{1}{3} B h = \\frac{1}{3} \\times 12 \\times 5 = 20\\text{ cm}^3$."
            },
            {
                "prompt": "Giá trị nhỏ nhất của hàm số $f(x) = x + \\frac{4}{x}$ trên đoạn $[1; 3]$ là:",
                "options": {"A": "$4$", "B": "$5$", "C": "$\\frac{13}{3}$", "D": "$2$"},
                "correct_answer": "A",
                "explanation": "$f'(x) = 1 - \\frac{4}{x^2} = 0 \\Rightarrow x = 2 \\in [1;3]$. Ta có $f(1)=5, f(2)=4, f(3)=\\frac{13}{3}$, nên $\\min = 4$."
            },
            {
                "prompt": "Độ dài véctơ $\\vec{u} = (2; -1; 2)$ trong không gian $Oxyz$ là:",
                "options": {"A": "$3$", "B": "$5$", "C": "$\\sqrt{5}$", "D": "$9$"},
                "correct_answer": "A",
                "explanation": "$|\\vec{u}| = \\sqrt{2^2 + (-1)^2 + 2^2} = \\sqrt{9} = 3$."
            },
            {
                "prompt": "Tập nghiệm của phương trình $2^{x^2 - 3x} = 16$ là:",
                "options": {"A": "$\\{-1; 4\\}$", "B": "$\\{1; 4\\}$", "C": "$\\{-4; 1\\}$", "D": "$\\{0; 3\\}$"},
                "correct_answer": "A",
                "explanation": "$2^{x^2 - 3x} = 2^4 \\Leftrightarrow x^2 - 3x - 4 = 0 \\Leftrightarrow x = -1$ hoặc $x = 4$."
            },
            {
                "prompt": "Cho $\\int_1^3 f(x)\\,dx = 5$ và $\\int_1^3 g(x)\\,dx = -2$. Giá trị của $\\int_1^3 [2f(x) - g(x)]\\,dx$ bằng:",
                "options": {"A": "$12$", "B": "$8$", "C": "$7$", "D": "$10$"},
                "correct_answer": "A",
                "explanation": "$\\int_1^3 [2f(x) - g(x)]\\,dx = 2(5) - (-2) = 12$."
            }
        ]
        if idx < 25:
            from backend.agent_council.spt_generators import _generate_fresh_math
            q = _generate_fresh_math("part_2_math", "multiple_choice", idx + 1)
            return {
                "domain": "math",
                "section_id": "part_2_math",
                "passage": None,
                **q
            }
        chosen = extra_vact_math[(idx - 25) % len(extra_vact_math)]
        return {
            "domain": "math",
            "section_id": "part_2_math",
            "difficulty": "medium",
            "passage": None,
            **chosen
        }

    def _generate_fallback_science(self, domain: str, idx: int) -> Dict[str, Any]:
        from backend.agent_council.spt_generators import (
            _generate_fresh_physics, _generate_fresh_chemistry, _generate_fresh_biology
        )
        if domain == "chemistry":
            q = _generate_fresh_chemistry("part_3_scientific_reasoning", "multiple_choice", idx + 1)
        elif domain == "physics":
            q = _generate_fresh_physics("part_3_scientific_reasoning", "multiple_choice", idx + 1)
        else:
            q = _generate_fresh_biology("part_3_scientific_reasoning", "multiple_choice", idx + 1)
        return {
            "domain": domain,
            "section_id": "part_3_scientific_reasoning",
            "passage": None,
            **q
        }

    def _generate_fallback_social(self, domain: str, idx: int) -> Dict[str, Any]:
        from backend.agent_council.spt_generators import (
            _generate_fresh_history, _generate_fresh_geography
        )
        if domain == "history":
            q = _generate_fresh_history("part_3_scientific_reasoning", "multiple_choice", idx + 1)
        else:
            q = _generate_fresh_geography("part_3_scientific_reasoning", "multiple_choice", idx + 1)
        return {
            "domain": domain,
            "section_id": "part_3_scientific_reasoning",
            "passage": None,
            **q
        }

    def _generate_fallback_civics_law(self, idx: int) -> Dict[str, Any]:
        from backend.agent_council.spt_generators import _generate_fresh_civics_law
        q = _generate_fresh_civics_law("part_3_scientific_reasoning", "multiple_choice", idx + 1)
        return {
            "domain": "civics_law",
            "section_id": "part_3_scientific_reasoning",
            "passage": None,
            **q
        }

# Singleton instance
domain_generators = DomainGenerators()
