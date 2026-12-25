# Hướng dẫn gán nhãn cảm xúc ViGoMix-Emo, phiên bản 2 (cho người gán nhãn)

Ngày: 2026-12-11. Thay cho `hướng dẫn pilot 1` (phiên bản 1) từ pilot 2 trở đi.
Bộ 28 nhãn và định nghĩa gốc vẫn là của `../prompts/emotion.md`. Phiên bản 2 bổ sung **căn cứ để gán**, **quy tắc số lượng nhãn** và **cách chọn giữa các nhãn gần nghĩa**, rút ra từ 123 trường hợp lệch trong pilot 1.

> Lượt bỏ phiếu của 3 LLM dùng phiên bản 1. Cột `suggested` vì thế có thể chứa nhãn mà phiên bản 2 không cho phép (ví dụ `neutral` đi cùng nhãn khác). Đó là gợi ý, không phải đáp án.

---

## 1. Nguyên tắc chung

1. **Gán cảm xúc hoặc thái độ của người viết**, thể hiện trong chính bình luận. Không gán cảm xúc của nhân vật được nhắc tới, của người trong video, hay của lời bài hát hoặc câu trích dẫn.
2. **Chỉ dựa vào chữ có trong bình luận.** Không đoán ngữ cảnh video, không đoán người viết "chắc là đang nghĩ gì".
3. **Đọc phần tiếng Việt và tiếng Anh như một câu.** Từ tiếng Anh được hiểu theo nghĩa mà người Việt dùng trên mạng (xem mục 7).
4. **Ít mà chắc hơn nhiều mà đoán.** Khi phân vân giữa có và không gán một nhãn, **không gán**.
5. **Làm một mình.** Không xem file của người kia, không trao đổi về từng bình luận trong lúc làm, **không dùng AI** để chọn, kiểm tra hay sửa nhãn. Kiểm tra lỗi định dạng (gõ sai tên nhãn, dấu ngăn cách) thì được. (Chốt 2026-12-11.)

---

## 2. Căn cứ để gán một nhãn: phép thử trích dẫn

Một nhãn chỉ được gán khi bạn **chỉ ra được một cụm từ cụ thể** trong bình luận thể hiện cảm xúc đó. Tự hỏi:

> "Nếu phải gạch chân, mình gạch chân chữ nào để chứng minh nhãn này?"

- Gạch chân được một từ hay cụm từ, emoji đi kèm lời, hoặc dấu câu cảm thán rõ ràng → được gán.
- Chỉ dựa vào **chủ đề** (bài nói về cái chết, chiến tranh, bệnh tật…) → **không** gán. Chủ đề buồn không có nghĩa là người viết buồn.
- Chỉ dựa vào **cảm giác chung** ("đọc thấy có vẻ vui vui") → **không** gán.
- **Emoji đứng một mình** không đủ để gán. Emoji chỉ củng cố cho lời. Ví dụ `:))` hay `😂` ở cuối một câu thông tin bình thường thường chỉ làm giọng nhẹ đi, chưa phải `amusement`.
- **Chửi thề** không tự động là `anger`. Nó có thể là nhấn mạnh (`vl hay quá` → `admiration`).

---

## 3. Số lượng nhãn

### 3.1 Mặc định là MỘT nhãn

Phần lớn bình luận chỉ cần một nhãn: cảm xúc **chính** mà người viết muốn truyền đạt.

### 3.2 Chỉ thêm nhãn thứ hai khi đủ CẢ HAI điều kiện

1. Có **một cụm từ khác**, tách biệt với cụm từ của nhãn thứ nhất, và
2. Cụm từ đó thể hiện một cảm xúc **khác loại**, không phải sắc thái gần nghĩa của nhãn đầu (xem mục 5).

Ví dụ:
- "Cảm ơn chị nhiều, video quá đỉnh luôn" → `gratitude;admiration`: hai cụm riêng ("cảm ơn", "quá đỉnh"), hai cảm xúc khác loại.
- "Hay quá, xuất sắc, đỉnh thật sự" → chỉ `admiration`: ba cụm nhưng cùng một cảm xúc.
- "Bực mình thật, làm ăn kiểu gì vậy" → chỉ `annoyance`, **không** thêm `anger` hay `disapproval`, vì cả câu là cùng một sự bực bội. Chỉ thêm `disapproval` khi có một ý **phản đối quan điểm hay hành động** được nói riêng ra, ví dụ "…, mình không đồng ý cách xử lý này".

### 3.3 Nhãn thứ ba trở lên rất hiếm

Chỉ gán khi bình luận dài và có ba ý cảm xúc **tách biệt rõ ràng**. Nếu gán từ 3 nhãn trở lên, **ghi `note`** cụm từ cho từng nhãn.

### 3.4 Không gán nhãn "cho chắc"

Không thêm nhãn chỉ vì nó "cũng có thể đúng", vì hay đi cùng nhãn kia, hay vì có trong `suggested`.

---

## 4. `neutral` và `unknown`

### 4.1 `neutral` luôn đứng một mình

- **Đã gán `neutral` thì không gán thêm nhãn nào khác.** `neutral;joy` là sai định dạng.
- Nếu tìm được dù chỉ một cảm xúc qua được phép thử trích dẫn → **không** dùng `neutral`, chỉ gán cảm xúc đó.

### 4.2 Khi nào là `neutral`

Bình luận **hiểu được**, nhưng **không có** cụm từ nào thể hiện cảm xúc hay thái độ trong 27 nhãn:
- nêu thông tin, kể sự việc, mô tả: "Video dài 12 phút, phần setting ở cuối";
- câu hỏi thông tin thuần túy, không có lời xin: "Cái này giá bao nhiêu ạ?", "Công ty nào vậy ạ?" (lời **xin** link hay thông tin là `desire`, xem 5.3);
- góp ý kỹ thuật trung tính: "Nên format ổ cứng sang exFAT nhé";
- lời chào hay xã giao không kèm cảm xúc: "Hello mọi người".

### 4.3 Khi nào là `unknown`

Không quyết định được vì:
- **thiếu ngữ cảnh bắt buộc** ("như trên đó bro", trả lời một bình luận không có ở đây);
- **mỉa mai không rõ** (không biết người viết khen thật hay châm biếm);
- **không hiểu được** (lỗi gõ nặng, tiếng khác, toàn ký hiệu);
- **không phải lời của người viết** (chỉ chép lời bài hát, quảng cáo, spam).

`neutral` nghĩa là "hiểu rồi, không có cảm xúc". `unknown` nghĩa là "không xác định được". **Không dùng `neutral` thay cho `unknown`.**

---

## 5. Chọn giữa các nhãn gần nghĩa

Với mỗi nhóm dưới đây, **chọn một nhãn**. Chỉ gán hai nhãn trong cùng nhóm khi có hai cụm từ riêng, mỗi cụm thỏa đúng định nghĩa của một nhãn.

### 5.1 Khen và đồng tình: `admiration` / `approval`

| Nhãn | Đối tượng | Dấu hiệu |
|---|---|---|
| `admiration` | **Phẩm chất, năng lực, sản phẩm** của người hoặc vật | "giỏi", "đỉnh", "hay quá", "đẹp", "xuất sắc", "slay", "pro" |
| `approval` | **Ý kiến, quan điểm, hành động** | "đúng", "chuẩn", "đồng ý", "ủng hộ", "nói rất đúng", "+1" |

- "Anh nói chuẩn quá" → `approval`. "Anh hát hay quá" → `admiration`.
- "Video rất hay và bổ ích" → `admiration` (khen chất lượng sản phẩm).

### 5.2 Tiêu cực: `annoyance` / `anger` / `disapproval` / `disgust`

Chọn theo **loại** và **mức độ**:

| Nhãn | Khi nào |
|---|---|
| `disapproval` | Phản đối, chê, không đồng tình với ý kiến hay hành động, **giọng bình tĩnh**: "sai rồi", "không nên", "làm vậy là không ổn" |
| `annoyance` | **Bực, khó chịu, phiền, chán** ở mức vừa: "bực", "chán", "phiền", "nhảm", "mệt ghê" |
| `anger` | **Giận dữ mạnh**: lăng mạ, đe dọa, chửi rủa nhắm vào ai đó kèm giận dữ, "tức điên", viết hoa gào thét |
| `disgust` | **Ghê tởm, kinh tởm, phản cảm mạnh**: "kinh tởm", "ói", "ghê", "bẩn thỉu" |

- **Không gán cùng lúc `annoyance` và `anger`.** Chọn theo mức độ.
- Chê, phê bình **không** tự động là `disgust`.
- Viết hoa toàn bộ chưa chắc là `anger`; phải có lời giận dữ đi kèm.

### 5.3 Câu hỏi và mong muốn: `neutral` / `curiosity` / `confusion` / `desire`

Đây là ranh giới hay lệch nhất trong pilot 1.

| Nhãn | Khi nào | Ví dụ |
|---|---|---|
| `neutral` | **Câu hỏi** thông tin thuần túy, không có lời xin hay mong muốn | "Công ty nào vậy ạ?", "Cái này giá bao nhiêu?" |
| `curiosity` | Có **dấu hiệu hứng thú muốn biết** | "Tò mò quá, sao lại vậy nhỉ?", "Mình rất muốn biết phần tiếp theo ra sao" |
| `confusion` | Có **dấu hiệu không hiểu, rối** | "Mình không hiểu đoạn này", "Ủa sao lại thế???", "chưa hiểu lắm" |
| `desire` | Người viết **muốn có, muốn làm, muốn trải nghiệm** điều gì; **xin** link, thông tin, tài liệu; hoặc **nhờ, mong người làm video làm điều gì** | "Cho mình xin link với", "Xin info công ty với ạ", "Ước gì mình có một cái", "Chị ra video về X đi ạ", "Mong có phần 2" |

- Một câu hỏi **chỉ có dấu chấm hỏi** → `neutral`, trừ khi có chữ thể hiện hứng thú hoặc không hiểu.
- **Lời xin hoặc lời nhờ** đều là `desire` (chốt 2026-12-11): "cho (mình) xin…", "xin…", "share giúp…", "gửi mình…", "chị ra video … đi", "mong / ước / muốn…".
- **Câu hỏi** chỉ hỏi thông tin, không có các từ xin hay nhờ ở trên → `neutral`: "Link mua ở đâu vậy?", "Công ty nào vậy?".
- "Hóng phần 2 quá!!!" có năng lượng mong chờ → `excitement` (xem 5.4).
- `curiosity` và `confusion` có thể đi cùng nhau chỉ khi có hai cụm riêng ("Mình không hiểu đoạn này, tò mò quá không biết tác giả nghĩ gì").

### 5.4 Vui: `joy` / `amusement` / `excitement`

| Nhãn | Khi nào |
|---|---|
| `amusement` | Thấy **buồn cười**: "haha", "=))", "😂" **đi kèm một điều gây cười**, "cười xỉu", "hài vl" |
| `joy` | **Vui, hạnh phúc** nói chung: "vui quá", "hạnh phúc", "sướng" |
| `excitement` | **Phấn khích, háo hức, mong chờ** đầy năng lượng: "hóng quá!!!", "háo hức", "phê quá" |

- `:))` hay `haha` dùng để làm mềm câu, không có gì gây cười → **không** gán `amusement`.
- "Hóng phần 2 quá!!!" → `excitement` (có năng lượng mong chờ). "Mong có phần 2" → `desire`.

### 5.5 Buồn: `sadness` / `disappointment` / `grief`

| Nhãn | Khi nào |
|---|---|
| `disappointment` | Hụt hẫng vì **kỳ vọng không được đáp ứng**: "thất vọng", "tưởng hay ai ngờ", "phí tiền" |
| `sadness` | **Buồn** nói chung: "buồn quá", "thương quá 😢", "đau lòng" |
| `grief` | Đau buồn sâu sắc vì **mất mát** (người mất, mất người thân): "RIP", "an nghỉ", "mất rồi đau quá" |

- Chủ đề tang lễ hay chiến tranh mà người viết **không bày tỏ** nỗi buồn → không gán.

### 5.6 Lo và sợ: `fear` / `nervousness`

- `fear`: sợ một **mối nguy, đe dọa** ("sợ thật", "kinh hoàng", "nghĩ thôi đã thấy sợ").
- `nervousness`: **lo lắng, hồi hộp** trước điều chưa chắc ("lo quá", "hồi hộp", "run").
- Nói về chuyện nguy hiểm mà không bày tỏ sợ hãi → không gán.

### 5.7 Quan tâm, yêu thương, biết ơn, lạc quan: `caring` / `love` / `gratitude` / `optimism`

| Nhãn | Khi nào |
|---|---|
| `gratitude` | **Cảm ơn**: "cảm ơn", "thanks", "biết ơn" |
| `caring` | **Quan tâm, động viên, chúc** cho người khác: "giữ sức khỏe nhé", "cố lên", "chúc chị năm mới vạn sự như ý" |
| `love` | **Yêu mến, gắn bó**: "yêu chị", "mê quá", "thương anh nhiều ❤️" (tình cảm với người hoặc vật) |
| `optimism` | **Hy vọng, tin vào kết quả tốt**: "mong mọi chuyện sẽ ổn", "chắc chắn sẽ thành công", "năm sau sẽ tốt hơn" |

- Lời chúc cho **người khác** → `caring`. Hy vọng về **một kết quả, tương lai** → `optimism` (chốt 2026-12-11).
- "Cảm ơn ạ" xã giao ở cuối câu hỏi vẫn là `gratitude` nếu có chữ cảm ơn, nhưng **không** thêm `caring` hay `love` chỉ vì lịch sự.

### 5.8 Nhận ra và ngạc nhiên: `realization` / `surprise`

- `realization`: có chữ cho thấy **vừa hiểu ra hay vừa biết**: "giờ mới biết", "hóa ra", "à ra là vậy", "mới nhận ra".
- `surprise`: có chữ cho thấy **bất ngờ**: "bất ngờ", "không ngờ", "wow", "trời ơi thật á".
- Chỉ **kể lại một thông tin** (không có các chữ trên) → không gán `realization`.

### 5.9 Nhẹ nhõm: `relief`

Phải chỉ ra được **nỗi lo đã qua**: "may quá", "may mà", "đỡ lo", "nhẹ cả người", "phew, cuối cùng cũng xong". Vui chung chung → `joy`, không phải `relief`.

### 5.10 Về bản thân: `pride` / `embarrassment` / `remorse`

- `pride`: "tự hào", "hãnh diện", tự hào về bản thân hay **nhóm mình gắn bó** ("tự hào là người Việt Nam").
- `embarrassment`: **ngượng, xấu hổ** về chính mình ("quê quá", "ngại ghê", "xấu hổ").
- `remorse`: **hối lỗi, tự trách** vì việc mình làm ("mình sai rồi", "hối hận vì đã…"). Chữ "sorry" hay "xin lỗi" xã giao thôi thì chưa đủ.

---

## 6. Các tình huống đặc biệt

- **Phủ định**: "không hề thất vọng" thì **không** gán `disappointment`. Xét xem câu còn cảm xúc nào khác ("không hề thất vọng, quá tuyệt" → `admiration`).
- **Mỉa mai**: chỉ gán theo nghĩa thật khi mỉa mai **rõ ràng** từ chữ trong câu ("Hay thật, mất file luôn, great job" → `annoyance`). Không chắc → `unknown`.
- **Trích dẫn, lời bài hát**: chỉ gán cảm xúc trong **lời bình của người viết** về câu trích, không gán cảm xúc của chính câu trích.
- **Bình luận dài nhiều ý**: vẫn áp dụng mục 3. Chọn tối đa các cảm xúc có cụm từ riêng; không gán mọi cảm xúc thoáng qua.

---

## 7. Từ tiếng Anh và tiếng lóng thường gặp

Gán theo nghĩa trong ngữ cảnh. Bảng dưới là gợi ý thường gặp, trừ hai dòng `cringe` và `chill, vibe` là quy tắc đã chốt (2026-12-11).

| Từ | Thường là |
|---|---|
| slay, pro, đỉnh, out trình, 10 điểm | `admiration` |
| agree, chuẩn, real, true | `approval` |
| cringe | **Quy tắc:** `embarrassment` khi ngượng thay cho ai đó; `disgust` khi phản cảm mạnh; chọn một, không gán cả hai |
| omg, wow | `surprise`, nếu có điều bất ngờ |
| lol, =)), 😂 | `amusement`, nếu có điều gây cười |
| hype, hóng | `excitement` |
| sad, buồn | `sadness` |
| wtf | `annoyance`, `anger` hoặc `surprise`, tùy câu |
| thanks, tks | `gratitude` |
| chill, vibe | **Quy tắc:** không tự thành cảm xúc; chỉ gán theo phần còn lại của câu ("vibe đỉnh quá" → `admiration` vì "đỉnh quá") |

---

## 8. Cột `suggested`

- **Đọc bình luận và tự quyết định trước**, sau đó mới nhìn `suggested` để kiểm tra mình có bỏ sót gì không.
- Chỉ thêm một nhãn từ `suggested` nếu nó **qua được phép thử trích dẫn** (mục 2) và **quy tắc số lượng** (mục 3).
- `suggested` là hợp các nhãn của 3 model, nên thường **nhiều hơn** cần thiết. Không chép nguyên cột này.

---

## 9. Định dạng và kiểm tra trước khi nộp

- `labels`: mã nhãn tiếng Anh, chữ thường, ngăn bằng `;`, không có khoảng trắng: `gratitude;admiration`.
- `neutral` đứng một mình. `unknown` đứng một mình. Không để trống.
- `note`: bắt buộc khi gán từ 3 nhãn trở lên hoặc khi dùng `unknown`; tùy chọn khi phân vân.
- Tên nhãn hợp lệ (28): admiration, amusement, anger, annoyance, approval, caring, confusion, curiosity, desire, disappointment, disapproval, disgust, embarrassment, excitement, fear, gratitude, grief, joy, love, nervousness, optimism, pride, realization, relief, remorse, sadness, surprise, neutral (và `unknown`).

**Tự kiểm tra từng dòng:**
1. Mỗi nhãn đã có cụm từ để gạch chân chưa?
2. Có hai nhãn nào cùng nhóm ở mục 5 mà chỉ có một cụm từ không? Nếu có, bỏ bớt một.
3. Nếu có `neutral`: có nhãn nào khác đi kèm không? Không được có.
4. Đang gán theo cảm xúc của người viết, hay theo chủ đề hoặc nhân vật?
5. Đây là `neutral` (hiểu, không có cảm xúc) hay `unknown` (không xác định được)?

---

## 10. Người phân xử

- Đọc `text`, `label_A`, `label_B`. Áp dụng **đúng hướng dẫn này**, không theo đa số model.
- `final_label` có thể là nhãn của A, của B, phần chung của hai người, hoặc nhãn khác nếu cả hai đều sai theo hướng dẫn.
- Ghi `reason` ngắn, dẫn **mục** trong hướng dẫn (ví dụ "5.3: câu hỏi thông tin, không có lời xin → neutral"). Những lý do lặp lại nhiều lần sẽ được đưa vào phiên bản sau.

---

## Thay đổi so với phiên bản 1

| Mục | Thay đổi | Lý do (pilot 1) |
|---|---|---|
| 2 | Thêm phép thử trích dẫn; chủ đề và emoji đứng riêng không đủ | Nhiều nhãn gán theo chủ đề hay cảm giác chung |
| 3 | Mặc định 1 nhãn; nhãn thứ hai cần cụm từ riêng và cảm xúc khác loại; từ 3 nhãn phải ghi chú | A trung bình 2,07 nhãn, B 1,47; 69/123 trường hợp lệch là do thêm nhãn |
| 4 | `neutral` tuyệt đối đứng một mình; phân biệt `neutral` / `unknown` | 23 trường hợp lệch `neutral` với một cảm xúc |
| 5.1 | Quy tắc `admiration` / `approval` | 6 trường hợp lệch |
| 5.2 | Không gán cùng lúc `annoyance` + `anger`; tiêu chí cho `anger` | `anger`: A 8, B 0 (κ 0) |
| 5.3 | Bảng `neutral` / `curiosity` / `confusion` / `desire`; lời xin hoặc nhờ (xin link, thông tin, nhờ ra video) là `desire`, câu hỏi thuần túy là `neutral` (nhóm chốt 2026-12-11) | Lệch `desire`/`neutral` 7, `curiosity`/`neutral` 5; κ `curiosity` 0,26 |
| 5.4 | `amusement` cần điều gây cười, không chỉ `:))` | `amusement`: A 31, B 16 |
| 5.8–5.9 | Dấu hiệu bắt buộc cho `realization` và `relief` | κ 0,19 và 0,24 |
| 1, 8 | Không dùng AI (chốt 2026-12-11); tự quyết định trước khi xem `suggested` | Đảm bảo hai người độc lập và giảm việc bị gợi ý dẫn dắt |
| 7 | `cringe` → `embarrassment` hoặc `disgust` (chọn một); `chill`/`vibe` không tự thành cảm xúc (chốt 2026-12-11) | Thống nhất cách đọc tiếng lóng tiếng Anh |
