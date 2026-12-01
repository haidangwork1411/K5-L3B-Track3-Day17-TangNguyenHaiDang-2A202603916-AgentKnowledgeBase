# Báo cáo Lab Day 17 — Agent Knowledge Base

**Họ tên:** Tăng Nguyễn Hải Đăng · **MSSV:** 2A202603916\
**Provider:** Gemini Direct · **FAST:** `gemini-3.1-flash-lite` · **STRONG:** `gemini-3.5-flash-lite`

**Sử dụng AI:** ChatGPT hỗ trợ rà soát kết quả và đề xuất cách trình bày.
## 0. Đọc repo

Sáu hệ thống dùng cùng 25 câu và model STRONG để tạo câu trả lời; các hệ retrieval dùng generator chung, còn `closed_book` dùng prompt riêng. `llm.imap()` gộp usage từ các worker vào counter của caller. Bảng benchmark đo chi phí hệ thống, không gồm chi phí judge.

Metadata gồm `url`, `title`, `section`, `prev`, `next`, `links`, `symbols` và `markdown`. Graph dùng `section`, `next`, `links`, `symbols`; agent có thể theo `links` và `next`. `prev` được lưu nhưng không thấy được dùng trong các đường đi này. Các loại câu: `single_hop`, `multi_hop`, `aggregation`, `cross_component`, `conflict`, `unanswerable`. Không có dự đoán trước benchmark được ghi nhận.

## 1. Khám phá corpus

| Section | Trang | Section | Trang |
|---|---:|---|---:|
| about | 5 | basics | 8 |
| best-practices | 7 | examples | 13 |
| features | 12 | graph-nexus | 3 |
| installing | 10 | integrations | 6 |
| site | 1 | timeline-js | 24 |
| timeline-react | 21 | **Tổng** | **110** |

Đo `len(markdown)` sau front matter: dài nhất `graph-nexus-timeline-js-api` **41.246 ký tự**, ngắn nhất `examples-teammessages` **105 ký tự**. Jaccard shingle 5 từ ≥ 0,5 giữa các section cho **16 cặp near-duplicate**; khi compile, thuật toán đánh dấu **16 trang** là bản trùng. Symbols phổ biến: `Chart.load` 12 trang, `Chart.layout` 10, `Chart.foreground` 8.

Các chunk gần trùng có thể chiếm nhiều vị trí top-k, giảm cơ hội tìm thông tin bổ sung. Thông tin về cùng API nằm ở nhiều trang cũng khiến câu hỏi cần kết hợp nguồn khó giải quyết chỉ bằng từ khóa.

## 2. Chunking, BM25 và flat RAG

Số gold page có trong top-6 chunk:

| Câu | Fixed | Heading | Câu | Fixed | Heading |
|---|---:|---:|---|---:|---:|
| q01 | 1/1 | 1/1 | q04 | 2/2 | 2/2 |
| q09 | 1/2 | 1/2 | q11 | 2/3 | 3/3 |
| q18 | 1/2 | 1/2 | | | |

Trên 23 câu có gold page, mean page recall của fixed là **92,03%**, heading **93,48%**; cả hai có ít nhất một gold page ở 23/23 câu. Breadcrumb giữ ngữ cảnh tiêu đề sau khi tách chunk; tokenizer hỗ trợ khớp tên API dạng camelCase và dotted names. Ở q11, heading tìm đủ ba gold page thay vì hai.

## 3. Agentic loop

| Câu | Bước | Action và lý do dừng | Calls agentic / flat | Token in/out agentic so với flat |
|---|---:|---|---:|---|
| q01 | 1 | answer; judge báo đủ | 2 / 1 | 956/54 so với 578/35 |
| q07 | 3 | follow_links → search → answer | 4 / 1 | 4.500/176 so với 1.175/66 |
| q24 | 4 | search → search → search → answer; vẫn báo thiếu | 5 / 1 | 8.593/197 so với 929/7 |

Agentic tìm nhiều bước làm tăng calls, token và latency nhưng accuracy tổng thể không vượt flat. Ở q07, controller báo context đủ nhưng generator vẫn từ chối trả lời.

## 4. Compiled wiki

Wiki xử lý **110 trang**, đánh dấu **16 trang trùng** và sinh **22 topic**. Hai claim PDF đối lập nằm ở hai topic; giới hạn lựa chọn `related_facts` khiến chúng không cùng xuất hiện trong context compilation, nên **không tạo dòng `CONFLICT:` đúng cả hai phía**. Wiki RAG vẫn nêu được mâu thuẫn ở q11 và được judge chấm 1. Nguồn `graph-nexus-features-pdf-export` nói không cần dependency; `graph-nexus-about-security` nói cần PDFKit, tùy chọn SVG-to-PDFKit.

| Index wiki | Calls | Token in/out | Paid-tier equivalent |
|---|---:|---:|---:|
| Smoke | 18 | 13.044 / 4.690 | $0,01405195 |
| Full build cuối | 122 | 185.403 / 40.031 | $0,12961650 |
| Cộng dồn | 140 | 198.447 / 44.721 | $0,14366845 |

## 5. Knowledge graph

Graph có **658 node, 2.414 cạnh**. Node: Page 110, Section 11, Symbol 266, Object 11, Feature 60, Option 79, Value 27, Library 24, Method 31, Mode 3, Component 24, Event 12. Cạnh theo layer: deterministic **1.242**, LLM **357**, derived **815**.

| Quan hệ | Cạnh | Quan hệ | Cạnh |
|---|---:|---|---:|
| MENTIONED_IN | 499 | MENTIONS | 434 |
| LINKS_TO | 347 | RELATED | 316 |
| MEMBER_OF | 256 | IN_SECTION | 110 |
| PART_OF | 110 | CONFIGURED_BY | 105 |
| NEXT | 95 | REQUIRES | 75 |
| DEFAULT_IS | 36 | ALTERNATIVE_TO | 9 |
| REPLACED_BY | 9 | INCOMPATIBLE_WITH | 8 |
| IGNORES | 5 | | |

Ba triple hữu ích: `Chart.load —REQUIRES→ GraphNexus.create` [graph-nexus-basics-loading-data]; `map mode —REQUIRES→ Leaflet` [graph-nexus-basics-map-mode]; `PDF Export —CONFIGURED_BY→ Chart.export` [graph-nexus-features-pdf-export].

Trong 364 triple ứng viên, nhận 357 và loại **7/364 = 1,92%**: sai ontology **2/364 = 0,55%**, sai evidence **2/364 = 0,55%**, malformed **3/364 = 0,82%**. Triple sai lọt `GraphNexus.create —REQUIRES→ Chart.load` [graph-nexus-basics-chart-basics] đảo chiều quan hệ: quote có thật nên qua bộ lọc evidence.

Index graph: smoke **10 calls, $0,00280350**; full build cuối **100 calls, $0,11265140**; cộng dồn **110 calls, 146.983 input / 28.544 output tokens, $0,11545490** paid-tier equivalent.

## 6. GraphRAG

Với q11, subgraph và flat top-6 đều có ba gold page: `graph-nexus-features-pdf-export`, `graph-nexus-about-security`, `graph-nexus-integrations-third-party-libraries`.

| Điều kiện | Node | Cạnh | Trang trong subgraph | Context |
|---|---:|---:|---:|---:|
| Có hub cut-off | 160 | 361 | 59 | 9.791 ký tự |
| Không cut-off | 232 | 503 | 88 | 9.791 ký tự |

Bỏ cut-off làm graph mở rộng nhưng context cuối và answer q11 không đổi. Trong lần thử này, mở rộng không tạo thêm lợi ích ở đầu ra; answer graph vẫn chỉ chọn phía PDFKit, không nêu mâu thuẫn.

## 7. Benchmark

Có **150 kết quả duy nhất, 0 error**. Accuracy là **trung bình điểm judge 0/0,5/1**, không phải tỷ lệ câu hoàn toàn đúng. Recall bỏ qua hai câu không có gold page.

| System | Accuracy | Recall | Latency TB | Calls | Token in/out | Paid-equivalent/câu | Error |
|---|---:|---:|---:|---:|---:|---:|---:|
| closed_book | 34% | 0% | 8,58 s | 1,0 | 41/78 | $0,0002 | 0 |
| flat | 96% | 93% | 7,23 s | 1,0 | 1.051/67 | $0,0005 | 0 |
| agentic | 94% | 92% | 17,17 s | 2,3 | 2.187/123 | $0,0008 | 0 |
| wiki | 68% | 96% | 8,26 s | 1,0 | 1.762/46 | $0,0006 | 0 |
| graph | 80% | 83% | 8,46 s | 1,0 | 2.524/41 | $0,0009 | 0 |
| hybrid | 84% | 98% | 8,10 s | 1,0 | 2.660/46 | $0,0009 | 0 |

| Loại câu (n) | Closed | Flat | Agentic | Wiki | Graph | Hybrid |
|---|---:|---:|---:|---:|---:|---:|
| aggregation (2) | 0% | 75% | 50% | 50% | 50% | 50% |
| conflict (1) | 0% | 50% | 50% | 100% | 50% | 50% |
| cross-component (3) | 17% | 100% | 100% | 67% | 100% | 100% |
| multi-hop (4) | 38% | 100% | 100% | 100% | 25% | 50% |
| single-hop (13) | 42% | 100% | 100% | 54% | 96% | 96% |
| unanswerable (2) | 50% | 100% | 100% | 100% | 100% | 100% |

Flat đạt 100% ở nhóm multi-hop, graph đạt 25%; ngược lại ở q11 wiki đạt 1, còn flat và graph đạt 0,5. Các kiến trúc có thể có lợi thế khác nhau theo loại câu. Hybrid có recall 98% nhưng accuracy 84%, thấp hơn flat 96%: tìm đủ nguồn không đảm bảo generator tổng hợp đúng. Q11 của graph có recall 1,0 nhưng chỉ trả lời một phía.

Theo giá paid tier giả định, query cost của wiki và graph đều cao hơn flat, nên không có điểm hòa vốn hữu hạn so với flat trong lần đo này. Chi phí thực trả trên provider chưa được đối chiếu độc lập với billing.

Kiểm tra tay của học viên đồng ý với judge **5/5**: q07/agentic, q11/wiki, q17/graph, q23/hybrid, q24/flat. Generator và judge cùng model có thể chia sẻ thiên lệch; năm câu là mẫu nhỏ, không đại diện cho toàn bộ 150 kết quả.

Paired bootstrap 95%: lấy mẫu lại 25 câu có hoàn lại 1.000 lần, seed 17; khoảng phân vị 2,5%–97,5% cho hiệu accuracy *hệ thống trừ flat*: agentic **[−6; 0] điểm %**, wiki **[−46; −10]**, graph **[−32; −4]**, hybrid **[−24; −2]**. Khoảng của agentic chứa 0, nên chưa đủ bằng chứng agentic và flat khác nhau theo phép đo này.

Giới hạn: 25 câu, một lần benchmark, judge cùng model với generator và chỉ năm câu kiểm tra tay. Latency gồm pacing và cache replay, không phải thời gian inference thuần. Chi phí là paid-tier equivalent; actual provider charge chưa xác minh độc lập.

## 8. Khuyến nghị

Với corpus SDK tương tự bộ dữ liệu của lab, ưu tiên flat RAG vì đạt accuracy cao nhất, latency thấp và chi phí truy vấn thấp trong nhóm các hệ retrieval. Wiki có thể hữu ích khi cần tổng hợp hoặc đối chiếu nguồn mâu thuẫn, như q11. Graph và hybrid cần được đánh giá thêm trên corpus có nhiều quan hệ phức tạp. Vì benchmark chỉ có 25 câu, kết quả này chưa đủ để kết luận flat luôn tốt hơn các kiến trúc khác.
