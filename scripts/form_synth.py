"""Sinh tờ khai hoạt động báo chí của hãng nước ngoài (mẫu 01/BC-BNG) kèm nhãn từng trường, để train trat/formmodel.py.

Tờ khai thật có thông tin hộ chiếu nên không gom về train được. Tệp này tự dựng tờ khai: tên người, hãng, địa chỉ, số hộ
chiếu đều bịa từ các danh sách dưới đây. Mỗi tờ chọn ngẫu nhiên tiếng (Việt, Anh, song ngữ), cách ghi nhãn, thứ tự mục,
danh sách người theo khối, theo bảng hay viết liền thành đoạn, trường để trống, mục lạ không thuộc khuôn; rồi thêm lỗi như
OCR hay mắc: ngắt dòng giữa chừng, ô bảng bị cắt thành nhiều dòng, mất dấu, đọc "@" thành chữ khác.

Một tờ là {"text": chữ, "spans": [[đầu, cuối, nhãn, mới]], "starts": [vị trí bắt đầu từng người]}. "mới" là 0 khi đoạn chữ
nối tiếp đoạn trước của cùng trường, như ô bảng xuống dòng.

    python -m scripts.form_synth 5        # in thử năm tờ
"""
import random
import re
import sys

TOP = ["TITLE", "NUMBER", "AGENCY", "ADDRESS", "PHONE", "FAX", "EMAIL", "COUNTRY", "VISA", "PURPOSE", "CONTENT", "LOCATION",
       "TIME", "HOST", "SIGNER", "SIGNDATE"]
MEMBER = ["NAME", "DOB", "GENDER", "NAT", "NAT0", "PASS", "ISSUE", "EXPIRY", "POS", "MVISA", "MADDR", "MPHONE", "MFAX", "MEMAIL"]
LABELS = ["O"] + [f"{p}-{f}" for f in TOP + MEMBER for p in "BI"]

# nước: tên Việt, tên Anh, tính từ Anh, mã, mã điện thoại, thành phố, họ, tên
COUNTRIES = [
    ("Nhật Bản", "Japan", "Japanese", "JP", "81", "Tokyo Osaka Nagoya Kyoto Fukuoka", "Sato Suzuki Tanaka Kobayashi Yamamoto Kimura Hayashi Shimizu Mori Abe Ikeda Okada Endo Nishimura", "Haruto Yuki Kenji Sakura Aoi Daichi Naomi Emi Takumi Hiroshi Mei Ren"),
    ("Hàn Quốc", "South Korea", "Korean", "KR", "82", "Seoul Busan Incheon Daejeon", "Kim Lee Park Choi Jung Kang Cho Yoon Jang Lim Han Shin", "Min Ho|Ji Eun|Seo Yeon|Hyun Woo|Da Eun|Sang Hoon|Yu Jin|Tae Yang"),
    ("Trung Quốc", "China", "Chinese", "CN", "86", "Beijing Shanghai Guangzhou Shenzhen", "Wang Li Zhang Liu Chen Yang Zhao Huang Zhou Wu Xu Sun", "Wei Fang Min Jing Lei Yan Qiang Xiu|Ying Ming|Xiao Ling|Hao Ran"),
    ("Pháp", "France", "French", "FR", "33", "Paris Lyon Marseille Toulouse", "Martin Bernard Dubois Moreau Laurent Lefebvre Garnier Rousseau Girard Fontaine", "Luc Camille Julien Claire Antoine Sophie Hugo Manon Nicolas Élodie"),
    ("Đức", "Germany", "German", "DE", "49", "Berlin Hamburg Munich Köln Frankfurt", "Müller Schmidt Schneider Fischer Weber Wagner Becker Hoffmann Koch Richter", "Lukas Anna Jonas Lena Felix Katrin Stefan Greta Markus Julia"),
    ("Anh", "United Kingdom", "British", "GB", "44", "London Manchester Edinburgh Leeds", "Smith Johnson Williams Taylor Davies Evans Thomas Walker Wright Hughes", "Oliver Emily James Charlotte Harry Amelia George Sophie Daniel Lucy"),
    ("Mỹ", "United States", "American", "US", "1", "New York|Washington|Los Angeles|Chicago|Atlanta", "Anderson Miller Wilson Moore Clark Lewis Robinson Hall Young Baker", "Michael Jennifer David Sarah Robert Emma William Ashley Brian Megan"),
    ("Hoa Kỳ", "USA", "American", "US", "1", "New York|Boston|Seattle|Dallas", "Carter Mitchell Roberts Turner Phillips Campbell Parker Collins", "Kevin Laura Steven Rachel Eric Nicole Jason Amy"),
    ("Úc", "Australia", "Australian", "AU", "61", "Sydney Melbourne Canberra Perth", "Kelly Ryan Murphy Cooper Morgan Bailey Reid Hunter", "Liam Olivia Noah Isla Ethan Chloe Mason Zoe"),
    ("Nga", "Russia", "Russian", "RU", "7", "Moscow|Saint Petersburg|Kazan", "Ivanov Petrov Smirnov Kuznetsov Volkov Sokolov Lebedev Morozov", "Dmitry Olga Sergey Elena Alexei Natalia Pavel Irina"),
    ("Xinh-ga-po", "Singapore", "Singaporean", "SG", "65", "Singapore", "Tan Lim Ng Goh Koh Chua Teo Ong Low Seah", "Wei Jie|Hui Min|Jia Hao|Xin Yi|Kai Wen|Shu Fen|Boon Keng"),
    ("Singapore", "Singapore", "Singaporean", "SG", "65", "Singapore", "Lau Yeo Sim Chan Foo Heng", "Mei Ling|Zhi Hao|Pei Shan|Jun Wei"),
    ("Thái Lan", "Thailand", "Thai", "TH", "66", "Bangkok|Chiang Mai", "Saetang Srisuk Chaiyasit Wongsawat Thongchai Boonmee", "Somchai Malee Anong Niran Kanya Prasert Suda"),
    ("Lào", "Laos", "Lao", "LA", "856", "Vientiane|Luang Prabang", "Phommachanh Sisouk Vongsa Keomany Souvanna", "Khamla Bounmy Souk Noy Thongdy"),
    ("Cam-pu-chia", "Cambodia", "Cambodian", "KH", "855", "Phnom Penh|Siem Reap", "Sok Chan Heng Keo Nuon Pich", "Dara Sophea Vanna Rith Bopha"),
    ("Ấn Độ", "India", "Indian", "IN", "91", "New Delhi|Mumbai|Chennai", "Sharma Patel Gupta Reddy Kapoor Iyer Nair Verma", "Arjun Priya Rohan Ananya Vikram Kavya Sanjay Deepa"),
    ("Ý", "Italy", "Italian", "IT", "39", "Rome Milan Turin Naples", "Rossi Russo Ferrari Esposito Bianchi Romano Conti", "Marco Giulia Luca Francesca Paolo Chiara"),
    ("Tây Ban Nha", "Spain", "Spanish", "ES", "34", "Madrid Barcelona Valencia", "García López Fernández Sánchez Romero Torres Navarro", "Carlos Lucía Javier Marta Pablo Elena"),
    ("Hà Lan", "Netherlands", "Dutch", "NL", "31", "Amsterdam Rotterdam Utrecht", "de Vries|van den Berg|Bakker|Visser|Smit|Meijer", "Daan Sanne Bram Femke Thijs Lotte"),
    ("Thụy Điển", "Sweden", "Swedish", "SE", "46", "Stockholm Gothenburg", "Andersson Karlsson Nilsson Eriksson Larsson", "Erik Astrid Oskar Maja Gustav"),
    ("Ba Lan", "Poland", "Polish", "PL", "48", "Warsaw Krakow", "Nowak Kowalski Wiśniewski Zieliński", "Piotr Agnieszka Tomasz Magda"),
    ("Bra-xin", "Brazil", "Brazilian", "BR", "55", "Brasília|São Paulo|Rio de Janeiro", "Silva Santos Oliveira Pereira Costa", "João Beatriz Rafael Larissa Thiago"),
    ("Ca-na-đa", "Canada", "Canadian", "CA", "1", "Ottawa Toronto Vancouver Montreal", "Tremblay Roy Gagnon Macdonald Fraser", "Logan Avery Benjamin Sophie Nathan"),
    ("Cu Ba", "Cuba", "Cuban", "CU", "53", "Havana Santiago", "Rodríguez Pérez Castro Valdés", "Yanet Raúl Miguel Dayana"),
    ("In-đô-nê-xi-a", "Indonesia", "Indonesian", "ID", "62", "Jakarta Surabaya Bandung", "Wijaya Santoso Pratama Hidayat Lestari", "Budi Siti Agus Dewi Rizky"),
    ("Ma-lai-xi-a", "Malaysia", "Malaysian", "MY", "60", "Kuala Lumpur|Penang", "Abdullah Rahman Ismail Lim Wong", "Ahmad Nurul Farid Aisyah Hafiz"),
    ("Phi-líp-pin", "Philippines", "Filipino", "PH", "63", "Manila|Cebu", "Reyes Cruz Bautista Ocampo Mendoza", "Jose Angelica Mark Kristine Paolo"),
    ("Thụy Sĩ", "Switzerland", "Swiss", "CH", "41", "Geneva Zurich Bern", "Meier Keller Huber Graf Favre", "Urs Corinne Reto Nadia"),
    ("Bỉ", "Belgium", "Belgian", "BE", "32", "Brussels Antwerp Ghent", "Peeters Janssens Maes Claes", "Wout Elise Pieter Noor"),
    ("Việt Nam", "Vietnam", "Vietnamese", "VN", "84", "Hà Nội|Thành phố Hồ Chí Minh|Đà Nẵng", "Nguyễn Trần Lê Phạm Hoàng Vũ Đặng Bùi Đỗ Phan", "Minh Tuấn|Thu Hà|Quốc Bảo|Ngọc Lan|Đức Anh|Thanh Mai|Hải Yến|Văn Long"),
]
MEDIA = ["{c} Broadcasting Corporation", "{c} Television", "{c} Daily News", "The {c} Times", "{c} News Agency", "Radio {c} International",
         "{c} Public Media", "Tạp chí {c} Ngày nay", "Báo {c} Buổi sáng", "Hãng thông tấn {c}", "Đài Truyền hình {c}", "{c} Weekly Magazine",
         "{c} Documentary Films Ltd.", "{c} Press Association", "Channel {n} {c}", "{c} Business Review", "{p} Media Group", "{p} Pictures GmbH",
         "{p} News Network", "Công ty Truyền thông {p}", "{p} Production Co., Ltd", "{p} & Sons Broadcasting", "TV{n} {p}"]
REAL = ("BBC World Service|CNN International|ZDF|ARD Hauptstadtstudio|RAI Radiotelevisione Italiana|RTVE|KBS|SBS News|MBC|Al Jazeera English|The Guardian|Le Monde|Mainichi Shimbun|Jiji Press|"
        "TBS Television|Fuji Television Network|CCTV|Phoenix TV|Arirang TV|The Straits Times|National Geographic|Discovery Asia|TV5 Monde|Radio France Internationale|SVT Nyheter|NOS|VRT|"
        "The Korea Herald|Chosun Ilbo|Rossiya Segodnya|Prensa Latina|Lao National Television|Bangkok Post|Der Spiegel|El País|Netflix Studios Asia|ANSA|EFE|PTI").split("|")
BRAND = "Aurora Meridian Northwind Sakura Horizon Lumen Pacific Orion Delta Vertex Harbor Summit Nova Atlas Mosaic Polaris Crescent Emerald".split()
STREET = ["{w}-{x}-Strasse {n}", "{n} {w}-ro {k}-gil", "{n} {w} {x} Road", "{n} {w} Street", "{n} {w} Avenue", "{n} {w} Road, {k}F", "{n}-{k}-{m} {w}-ku", "{w}straße {n}", "{n} rue de {w}", "Tầng {k}, tòa nhà {w}, {n} phố {w}",
          "Số {n} đường {w}", "{n}/{k} {w} Lane", "Suite {n}, {w} Tower", "Level {k}, {n} {w} Boulevard", "P.O. Box {n}, {w}", "#{k}-{m} {w} Building, {n} {w} Road"]
WORD = ("Garden|River|Victoria|Central|Marina|Orchard|Station|Liberty|Queen|Maple|Shiba|Minato|Hibiya|Linden|Bertrand|Colbert|Goethe|Lý Thái Tổ|Kim Mã|Láng Hạ|"
        "Trần Hưng Đạo|Nguyễn Huệ|Lê Duẩn|Phan Đình Phùng").split("|")
JOBS_VI = ["Phóng viên", "Quay phim", "Biên tập viên", "Đạo diễn", "Nhà sản xuất", "Kỹ thuật viên ánh sáng", "Phóng viên ảnh", "Trợ lý sản xuất", "Thư ký trường quay",
           "Trưởng đoàn", "Trưởng đoàn, phóng viên", "Phó trưởng đoàn", "Người dẫn chương trình", "Kỹ sư âm thanh", "Trưởng đoàn, đạo diễn", "Phiên dịch", "Dựng phim"]
JOBS_EN = ["Reporter", "Cameraman", "Editor", "Director", "Producer", "Lighting technician", "Photojournalist", "Production assistant", "Head of delegation",
           "Head of delegation, producer", "Correspondent", "Sound engineer", "Presenter", "Team leader", "Video journalist", "Interpreter", "Senior correspondent"]
PROVINCES = ["Hà Nội", "Thành phố Hồ Chí Minh", "Đà Nẵng", "Huế", "Hải Phòng", "Cần Thơ", "Quảng Ninh", "Lào Cai", "Ninh Bình", "Thanh Hóa", "Nghệ An", "Hà Tĩnh", "Quảng Trị",
             "Quảng Ngãi", "Gia Lai", "Đắk Lắk", "Khánh Hòa", "Lâm Đồng", "Đồng Nai", "Tây Ninh", "An Giang", "Cà Mau", "Đồng Tháp", "Vĩnh Long", "Sơn La", "Điện Biên",
             "Lai Châu", "Lạng Sơn", "Cao Bằng", "Tuyên Quang", "Thái Nguyên", "Phú Thọ", "Bắc Ninh", "Hưng Yên", "Quảng Nam", "Bình Dương", "Hà Giang", "Hòa Bình", "Bến Tre"]
TOPIC_VI = ["làng nghề truyền thống", "chuyển đổi số trong nông nghiệp", "du lịch biển đảo", "xuất khẩu nông sản", "giáo dục vùng cao", "bảo tồn rừng ngập mặn", "ngành công nghiệp bán dẫn",
            "ẩm thực đường phố", "quan hệ hợp tác giữa hai nước", "năng lượng tái tạo", "thể thao học đường", "di sản văn hóa", "biến đổi khí hậu ở đồng bằng", "đời sống người lao động nhập cư"]
TOPIC_EN = ["traditional craft villages", "digital farming", "island tourism", "coffee exports", "schools in mountain areas", "mangrove protection", "the semiconductor industry",
            "street food culture", "bilateral cooperation", "renewable energy", "youth football", "world heritage sites", "climate change in the delta", "migrant workers"]
EVENT_VI = ["Diễn đàn Kinh tế Việt Nam {y}", "Hội nghị Cấp cao {o}", "Festival Huế {y}", "kỷ niệm {n} năm quan hệ ngoại giao Việt Nam và {c}", "chuyến thăm của Tổng thống {c}", "Đại hội Thể thao Đông Nam Á",
            "Triển lãm Quốc tế {o} {y}", "lễ hội đua thuyền", "Liên hoan phim quốc tế Hà Nội {y}", "doanh nghiệp {c} đầu tư tại Việt Nam", "hợp tác giữa Việt Nam và {c}", "Hội chợ Thương mại Việt Trung"]
EVENT_EN = ["the Vietnam Economic Forum {y}", "the {o} Summit {y}", "the Hue Festival {y}", "the state visit of the President of {c}", "{c} investment in Vietnam", "the {n}th anniversary of diplomatic ties with {c}",
            "the Hanoi International Film Festival {y}", "trade between Vietnam and {c}"]
GEAR = ["máy quay", "máy ảnh", "flycam", "micro không dây", "chân máy", "đèn LED", "máy tính xách tay", "bộ đàm", "camera", "drone", "tripod", "wireless microphone", "laptop", "lighting kit", "lens"]
MAKER = "Sony|Canon|Nikon|DJI|Panasonic|Blackmagic|RED|ARRI|Sennheiser|Rode|Manfrotto|Aputure|Apple|Lenovo|Dell|GoPro|Fujifilm|Leica|Zoom|Shure".split("|")
ACT_VI = ["Phỏng vấn lãnh đạo {x}", "Ghi hình tại {x}", "Tham quan và quay phim {x}", "Trao đổi với người dân {x}", "Chụp ảnh sinh hoạt ở {x}", "Dự họp báo do {x} tổ chức", "Quay phóng sự về {x}"]
ACT_EN = ["Interview the management of {x}", "Film at {x}", "Visit {x}", "Meet local residents near {x}", "Attend a press briefing at {x}", "Take photographs of {x}", "Produce a report on {x}"]
PLACE_VI = ["nhà máy dệt", "trường tiểu học", "hợp tác xã rau sạch", "cảng cá", "khu công nghệ cao", "bảo tàng tỉnh", "chợ đêm", "viện nghiên cứu lúa", "bệnh viện tuyến huyện", "khu tái định cư"]
PLACE_EN = ["a textile factory", "a primary school", "an organic farm", "the fishing port", "a high-tech park", "the provincial museum", "the night market", "a rice institute", "a district hospital"]
HOST_VI = ["Sở Ngoại vụ {p}", "Trung tâm Hướng dẫn Báo chí nước ngoài", "Sở Văn hóa, Thể thao và Du lịch {p}", "Ủy ban nhân dân {p}", "Bộ Ngoại giao", "Đại học Quốc gia {p}", "Hội Nhà báo {p}",
           "Đài Phát thanh và Truyền hình {p}", "Công ty Du lịch {p}", "Liên hiệp các tổ chức hữu nghị {p}"]
HOST_EN = ["Foreign Press Center, Ministry of Foreign Affairs", "Department of Foreign Affairs of {p}", "People's Committee of {p}", "{p} Department of Tourism", "Vietnam National University"]
MISSION = [("Đại sứ quán Việt Nam tại {c}", "Embassy of Vietnam in {c}"), ("Tổng Lãnh sự quán Việt Nam tại {t}", "Consulate General of Vietnam in {t}"),
           ("ĐSQ Việt Nam tại {c}", "Vietnamese Embassy in {t}"), ("Sân bay quốc tế Tân Sơn Nhất", "Tan Son Nhat International Airport"), ("Sân bay Nội Bài", "Noi Bai Airport"),
           ("Cửa khẩu quốc tế Lao Bảo", "Lao Bao border gate"), ("Sân bay quốc tế Đà Nẵng", "Da Nang International Airport")]
MONTH = "January February March April May June July August September October November December".split()

LABEL = {  # nhãn in trên tờ khai: các cách ghi tiếng Việt, tiếng Anh
    "AGENCY": (["Cơ quan", "Tên cơ quan báo chí", "Tên hãng", "Cơ quan báo chí", "Tổ chức", "Tên cơ quan/hãng thông tấn", "Đơn vị đề nghị"], ["Organisation", "Organization", "Name of organisation", "Media organisation", "News agency", "Company name"]),
    "ADDRESS": (["Địa chỉ", "Địa chỉ trụ sở", "Trụ sở chính", "Địa chỉ cơ quan"], ["Address", "Head office", "Office address"]),
    "PHONE": (["Điện thoại", "Số điện thoại", "ĐT", "Điện thoại cơ quan"], ["Telephone number", "Tel", "Phone", "Telephone"]),
    "FAX": (["Fax", "Số fax"], ["Facsimile", "Fax", "Fax number"]),
    "EMAIL": (["Email", "Thư điện tử", "E-mail", "Hộp thư điện tử"], ["Email", "E-mail", "Email address"]),
    "COUNTRY": (["Quốc gia", "Nước", "Quốc gia của hãng", "Quốc tịch của tổ chức"], ["Country", "Country of origin", "Based in"]),
    "VISA": (["Nơi nhận thị thực của đoàn", "Nơi đề nghị cấp thị thực cho đoàn", "Nơi nhận thị thực nhập cảnh"], ["Place to receive entry visa", "Visa collection point for the delegation"]),
    "PURPOSE": (["Mục đích chương trình", "Mục đích", "Mục đích hoạt động", "Mục đích chuyến đi"], ["Purpose", "Purpose of visit", "Purpose of the programme"]),
    "CONTENT": (["Nội dung chương trình", "Nội dung hoạt động", "Nội dung", "Nội dung làm việc"], ["Content", "Programme content", "Activities", "Content of activities"]),
    "TIME": (["Thời gian thực hiện", "Thời gian hoạt động", "Thời gian", "Thời gian dự kiến"], ["Time", "Period", "Duration", "Dates of activities"]),
    "LOCATION": (["Địa điểm hoạt động", "Địa điểm", "Địa bàn hoạt động", "Nơi hoạt động"], ["Place(s)", "Location", "Places to visit", "Locations"]),
    "HOST": (["Cơ quan đón tiếp", "Cơ quan mời", "Cơ quan phối hợp", "Đơn vị đón tiếp tại Việt Nam", "Cơ quan chủ trì đón đoàn"], ["Host organisation", "Hosting agency", "Host agency in Vietnam", "Receiving organisation"]),
    "NAME": (["Họ và tên", "Họ tên", "Họ và tên phóng viên", "Họ, tên"], ["Full name", "Name", "Name in full"]),
    "DOB": (["Ngày sinh", "Ngày, tháng, năm sinh", "Sinh ngày"], ["Date of birth", "DOB", "Born"]),
    "GENDER": (["Giới tính"], ["Gender", "Sex"]),
    "NAT": (["Quốc tịch hiện nay", "Quốc tịch", "Quốc tịch hiện tại"], ["Nationality", "Current nationality", "Citizenship"]),
    "NAT0": (["Quốc tịch gốc", "Quốc tịch khi sinh"], ["Original nationality", "Nationality at birth"]),
    "PASS": (["Số hộ chiếu", "Hộ chiếu số", "Hộ chiếu"], ["Passport number", "Passport No.", "Passport"]),
    "ISSUE": (["Ngày cấp", "Cấp ngày"], ["Date of issuance", "Issued on", "Date of issue"]),
    "EXPIRY": (["Ngày hết hạn", "Có giá trị đến", "Hết hạn"], ["Expiry date", "Valid until", "Date of expiry"]),
    "POS": (["Chức danh", "Chức vụ", "Nhiệm vụ trong đoàn", "Nghề nghiệp"], ["Title", "Position", "Job title", "Occupation"]),
    "MVISA": (["Nơi nhận thị thực", "Nơi nhận thị thực nhập cảnh", "Nơi cấp thị thực"], ["Place to receive entry visa", "Visa collected at", "Place of visa issue"]),
    "MADDR": (["Địa chỉ", "Địa chỉ liên hệ", "Nơi ở"], ["Address", "Contact address", "Home address"]),
    "MPHONE": (["Điện thoại", "Di động", "Điện thoại liên hệ"], ["Tel", "Mobile", "Phone"]),
    "MFAX": (["Fax"], ["Fax", "Facsimile"]),
    "MEMAIL": (["Email", "Thư điện tử"], ["Email", "E-mail"]),
}
EXTRA = [  # mục có trên một số tờ mà khuôn không hỏi; model phải bỏ qua
    (["Dự kiến câu hỏi phỏng vấn", "Câu hỏi phỏng vấn"], ["Questions for interview", "Proposed questions"], "question"),
    (["Kế hoạch đăng tải", "Dự kiến phát sóng", "Dự kiến phát hành/phát sóng"], ["Publication and broadcasting plan", "Broadcast plan"], "plan"),
    (["Thiết bị mang theo", "Phương tiện kỹ thuật"], ["Equipment", "Technical equipment"], "gear"),
    (["Người liên hệ", "Đầu mối liên hệ tại Việt Nam"], ["Contact person", "Local contact"], "contact"),
    (["Mã số thuế", "Số đăng ký kinh doanh"], ["Tax code", "Company registration number"], "digits"),
    (["Số thẻ nhà báo", "Số thẻ phóng viên"], ["Press card number", "Press card No."], "digits"),
    (["Trang web", "Website"], ["Website"], "web"),
    (["Ghi chú"], ["Notes", "Remarks"], "topic"),
    (["Đề nghị khác", "Yêu cầu hỗ trợ"], ["Other requests"], "topic"),
]


def topic(lang: str) -> str:
    """Đề tài đưa tin: chuyện chung chung hay một sự kiện có tên riêng, có năm, có tên nước."""
    if random.random() < 0.5:
        return random.choice(TOPIC_VI if lang == "vi" else TOPIC_EN)
    c = random.choice(COUNTRIES[:-1])
    return random.choice(EVENT_VI if lang == "vi" else EVENT_EN).format(y=random.randint(2026, 2028), n=random.randint(5, 75), c=c[0 if lang == "vi" else 1], o=random.choice(["ASEAN", "APEC", "ASEM", "Mekong", "G20"]))


def gear() -> str:
    """Một dòng trong danh mục thiết bị: hiệu máy, số máy trông giống tên người và số hộ chiếu nên phải có trong bộ train."""
    code = random.choice(["{a}{n}", "{a}-{n}", "{a}{b} {n}", "{b}{n}{a}"]).format(a=random.choice("ABCDEFXZ"), b=random.choice("PSRMKW"), n=random.randint(1, 9999))
    text = f"{random.randint(1, 4):02d} {random.choice(GEAR)} {random.choice(MAKER)} {code}"
    if random.random() < 0.35:
        text += random.choice([", số sê-ri ", ", S/N ", " serial ", " - "]) + passport()
    return text


def pick(text: str) -> str:
    return random.choice(text.split("|") if "|" in text else text.split())


def human(country: tuple) -> str:
    first, last = pick(country[7]), pick(country[6])
    if country[3] in ("JP", "KR", "CN", "SG", "VN", "KH"):
        name = f"{last} {first}" if random.random() < 0.85 else f"{first} {last}"
    else:
        name = f"{first} {last}" if random.random() < 0.8 else f"{first} {pick(country[7])} {last}"
    return name.upper() if random.random() < 0.15 else name


def day(low: int, high: int) -> tuple[int, int, int]:
    return random.randint(1, 28), random.randint(1, 12), random.randint(low, high)


def show(d: tuple, lang: str) -> str:
    a, b, y = d
    if lang == "en":
        return random.choice([f"{a:02d} {MONTH[b - 1]} {y}", f"{a} {MONTH[b - 1][:3]} {y}", f"{MONTH[b - 1]} {a}, {y}", f"{a:02d}/{b:02d}/{y}", f"{y}-{b:02d}-{a:02d}", f"{a:02d}.{b:02d}.{y}"])
    return random.choice([f"{a:02d}/{b:02d}/{y}"] * 4 + [f"{a}/{b}/{y}", f"ngày {a:02d} tháng {b:02d} năm {y}", f"{a:02d}-{b:02d}-{y}", f"{a:02d}.{b:02d}.{y}"])


def period(lang: str) -> str:
    a, b, y = day(2026, 2028)
    n = min(28, a + random.randint(1, 20))
    if random.random() < 0.3 and b < 12:
        end = (random.randint(1, 28), b + 1, y)
    else:
        end = (n, b, y)
    p, q = show((a, b, y), lang), show(end, lang)
    if lang == "en":
        same = [f"{a:02d} - {end[0]:02d} {MONTH[b - 1]} {y}", f"From {a} to {end[0]} {MONTH[b - 1]} {y}"] if end[1] == b else []
        return random.choice([f"From {p} to {q}", f"{p} - {q}", f"{p} to {q}", f"from {p} until {q}"] + same)
    same = [f"từ ngày {a} đến ngày {end[0]} tháng {b} năm {y}", f"{a:02d}-{end[0]:02d}/{b:02d}/{y}"] if end[1] == b else []
    return random.choice([f"Từ ngày {p} đến ngày {q}", f"từ {p} đến {q}", f"{p} - {q}", f"Từ {p} tới hết {q}"] + same).replace("ngày ngày", "ngày")


def phone(country: tuple) -> str:
    digits = "".join(random.choice("0123456789") for _ in range(random.choice([7, 8, 9])))
    parts = re.findall(r"\d{1,4}", digits)
    sep = random.choice([" ", "-", " ", "."])
    return random.choice([f"+{country[4]} ", f"+{country[4]}-", f"({country[4]}) ", "0", f"00{country[4]} "]) + sep.join(parts)


def address(country: tuple) -> str:
    s = random.choice(STREET).format(n=random.randint(1, 399), k=random.randint(1, 30), m=random.randint(1, 20), w=random.choice(WORD), x=random.choice(WORD))
    tail = [pick(country[5])]
    if random.random() < 0.6:
        tail[0] += f" {random.randint(10000, 99999)}"
    if random.random() < 0.6:
        tail.append(country[random.choice([0, 1])])
    return ", ".join([s] + tail)


def slug(text: str) -> str:
    import unicodedata
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return re.sub(r"[^a-z]", "", "".join(c for c in text if not unicodedata.combining(c)))


def email(who: str, domain: str) -> str:
    words = [slug(w) for w in who.split() if slug(w)] or ["info"]
    user = random.choice([".".join([words[0], words[-1]]), words[0] + words[-1], words[-1], words[0][:1] + words[-1], random.choice(["info", "press", "newsroom", "asia", "desk", "hanoi.bureau", "contact"])])
    if random.random() < 0.15:
        user += str(random.randint(1, 99))
    return f"{user}@{domain}"


def passport() -> str:
    return "".join(random.choice("ABCDEFGHKLMNPRTXYZ") for _ in range(random.choice([0, 1, 1, 2, 2]))) + "".join(random.choice("0123456789") for _ in range(random.choice([7, 7, 8, 9])))


CONFUSE = {"0": "O", "1": "l", "l": "1", "5": "S", "8": "B", "I": "l", "O": "0", "rn": "m", "í": "i", "ạ": "a", "ệ": "ê", "ố": "ô", "ữ": "ư", "ứ": "ư", "ờ": "ơ", "J": "O", "#": "+", ".": ",",
           ",": ".", "ư": "u", "ă": "â", "ẩ": "â", "ị": "i", "ộ": "ô", "H": "II", "w": "W", "g": "q", "-": "", "ü": "u", "é": "e"}


def noise(text: str, rate: float) -> str:
    """Lỗi đọc chữ: mỗi ký tự đổi thành ký tự hay nhầm với xác suất rate; "@" hỏng nhiều hơn hẳn, như OCR thật."""
    out = []
    for c in text:
        if c == "@" and random.random() < 0.55:
            out.append(random.choice([" ", " (", "a", " D", "Q", "(2 ", "/Q", "", "©", " a", "O"]))
        elif random.random() < rate:
            out.append(CONFUSE.get(c, random.choice(["", c, c, c + c if c.isalpha() else c])))
        else:
            out.append(c)
    return "".join(out)


class Page:
    """Gom chữ và nhãn của một tờ: add() nối đoạn chữ vào dòng đang viết, line() xuống dòng."""

    def __init__(self, rate: float):
        self.text, self.spans, self.starts, self.rate = "", [], [], rate

    def add(self, text: str, label: str | None = None, new: int = 1) -> None:
        text = noise(text, self.rate)
        if label and text.strip():
            left = len(text) - len(text.lstrip())
            self.spans.append([len(self.text) + left, len(self.text) + len(text.rstrip()), label, new])
        self.text += text

    def line(self) -> None:
        if not self.text.endswith("\n"):
            self.text += "\n"

    def start(self) -> None:
        self.starts.append(len(self.text))


def wrap(page: Page, width: int) -> None:
    """Ngắt dòng dài ở khoảng trắng, như chữ in hết lề giấy; đổi dấu cách thành xuống dòng nên vị trí nhãn không đổi."""
    chars, last, begin = list(page.text), -1, 0
    for i, c in enumerate(chars):
        if c == "\n":
            begin, last = i + 1, -1
        elif c == " ":
            last = i
        if i - begin > width and last > begin:
            chars[last] = "\n"
            begin, last = last + 1, -1
    page.text = "".join(chars)


def caption(key: str, style: str) -> str:
    vi, en = LABEL[key] if isinstance(key, str) else key
    a, b = random.choice(vi), random.choice(en)
    text = {"vi": a, "en": b, "both": random.choice([f"{a}/{b}", f"{a} / {b}", f"{a} ({b})", f"{b}/{a}" if random.random() < 0.2 else f"{a}/{b}"])}[style]
    return text


def person(country: tuple, lang: str, domain: str, office: str, lead: bool) -> dict:
    nat = country if random.random() < 0.8 else random.choice(COUNTRIES)
    word = lambda c: c[0] if lang == "vi" else random.choice([c[1], c[1], c[2]])
    name = human(nat)
    jobs = JOBS_VI if lang == "vi" else JOBS_EN
    job = random.choice([j for j in jobs if ("rưởng đoàn" in j or "Head" in j or "leader" in j) == lead])
    issue = day(2016, 2026)
    mission = random.choice(MISSION)[0 if lang == "vi" else 1].format(c=country[0 if lang == "vi" else 1], t=pick(country[5]))
    return {"NAME": name, "DOB": show(day(1955, 2003), lang), "GENDER": random.choice(["Nam", "Nữ"] if lang == "vi" else ["Male", "Female", "M", "F"]), "NAT": word(nat),
            "NAT0": word(nat if random.random() < 0.85 else random.choice(COUNTRIES)), "PASS": passport(), "ISSUE": show(issue, lang),
            "EXPIRY": show((issue[0], issue[1], issue[2] + random.choice([5, 10])), lang), "POS": job, "MVISA": mission,
            "MADDR": office if random.random() < 0.5 else address(country), "MPHONE": phone(country), "MFAX": phone(country), "MEMAIL": email(name, domain)}


EMPTY = ["", "", "", "........", ".....................", "-", "Không có", "N/A", "không"]
COLON = [": ", ": ", ": ", ":", " : ", " "]


def field(page: Page, key: str, value: str | None, style: str, colon: str) -> None:
    page.add(caption(key, style) + colon)
    if value is None:
        page.add(random.choice(EMPTY))
    else:
        page.add(value, key)


def people_blocks(page: Page, people: list[dict], style: str, keep: dict) -> None:
    """Mỗi người một khối "nhãn: giá trị", thứ tự gần như mẫu in, có dòng gộp hai ba trường."""
    groups = random.choice([
        [["NAME"], ["DOB", "GENDER"], ["NAT", "NAT0"], ["PASS"], ["ISSUE", "EXPIRY"], ["MADDR"], ["MPHONE", "MFAX", "MEMAIL"], ["POS"], ["MVISA"]],
        [["NAME"], ["DOB"], ["GENDER"], ["NAT"], ["NAT0"], ["PASS"], ["ISSUE"], ["EXPIRY"], ["MADDR"], ["MPHONE"], ["MFAX"], ["MEMAIL"], ["POS"], ["MVISA"]],
        [["NAME", "GENDER"], ["DOB", "NAT"], ["PASS", "ISSUE", "EXPIRY"], ["POS"], ["MPHONE", "MEMAIL"], ["MADDR"], ["MVISA"]],
        [["NAME"], ["POS"], ["DOB", "GENDER", "NAT"], ["NAT0"], ["PASS", "ISSUE", "EXPIRY"], ["MVISA"], ["MADDR"], ["MPHONE"], ["MEMAIL"]]])
    colon, gap = random.choice(COLON), random.choice(["   ", " ", "  ", " | ", "; ", ", "])
    number = random.choice(["{}. ", "{}) ", "({}) ", "Thành viên {}: ", "", "{}. ", "{}. "])
    under = random.random() < 0.08  # nhãn tiếng Anh in thành dòng riêng bên dưới
    for i, p in enumerate(people, 1):
        page.start()
        page.add(number.format(i) if "{}" in number else number)
        for g in groups:
            shown = [k for k in g if keep.get(k, True)]
            for j, k in enumerate(shown):
                if j:
                    page.add(gap)
                missing = k != "NAME" and random.random() < 0.05
                field(page, k, None if missing else p[k], style, colon)
            if shown:
                page.line()
                if under and style == "vi":
                    page.add(gap.join(random.choice(LABEL[k][1]) + ":" for k in shown))
                    page.line()
        if random.random() < 0.08:
            page.add(str(random.randint(1, 5)))
            page.line()


def people_table(page: Page, people: list[dict], style: str, keep: dict) -> None:
    """Danh sách kẻ bảng: OCR đọc từng hàng chữ nên ô dài bị cắt thành nhiều dòng, xen với ô bên cạnh."""
    columns = [k for k in random.choice([["NAME", "DOB", "GENDER", "NAT", "PASS", "ISSUE", "EXPIRY", "POS", "MVISA"], ["NAME", "GENDER", "DOB", "NAT", "NAT0", "PASS", "EXPIRY", "POS"],
                                         ["NAME", "POS", "DOB", "NAT", "PASS", "ISSUE", "EXPIRY", "MPHONE", "MEMAIL"], ["NAME", "DOB", "NAT", "PASS", "POS", "MVISA"], ["NAME", "PASS", "POS", "NAT"]])
               if keep.get(k, True)]
    stt, sep, middle = random.random() < 0.8, random.choice([" | ", " | ", " ", "  "]), random.random() < 0.3
    width = {k: random.choice([8, 10, 12, 16, 40]) for k in columns}

    def cells(text: str, limit: int) -> list[str]:
        out = [""]
        for w in text.split(" "):
            if out[-1] and len(out[-1]) + 1 + len(w) > limit:
                out.append(w)
            else:
                out[-1] = f"{out[-1]} {w}".strip()
        return out

    def row(parts: list[tuple[str | None, list[str]]]) -> None:
        height, used = max(len(c) for _, c in parts), set()
        for h in range(height):
            first = True
            for label, c in parts:
                at = h - ((height - len(c)) // 2 if middle else 0)
                if 0 <= at < len(c) and c[at]:
                    if not first:
                        page.add(sep)
                    page.add(c[at], label, 0 if label in used else 1)
                    used.add(label)
                    first = False
            page.line()

    head = [(None, cells(caption(k, style), width[k] + 4)) for k in columns]
    row(([(None, ["STT" if style != "en" else "No."])] if stt else []) + head)
    for i, p in enumerate(people, 1):
        page.start()
        row(([(None, [str(i)])] if stt else []) + [(k, cells(p[k], width[k])) for k in columns])


def people_prose(page: Page, people: list[dict], lang: str) -> None:
    """Danh sách viết liền thành câu, không có nhãn in sẵn."""
    vi = [("sinh ngày ", "DOB"), ("quốc tịch ", "NAT"), ("hộ chiếu số ", "PASS"), ("cấp ngày ", "ISSUE"), ("hết hạn ngày ", "EXPIRY"), ("chức danh ", "POS"), ("điện thoại ", "MPHONE"), ("email ", "MEMAIL"),
          ("nhận thị thực tại ", "MVISA"), ("giới tính ", "GENDER"), ("địa chỉ ", "MADDR"), ("quốc tịch gốc ", "NAT0")]
    en = [("born on ", "DOB"), ("nationality ", "NAT"), ("passport ", "PASS"), ("issued on ", "ISSUE"), ("valid until ", "EXPIRY"), ("title ", "POS"), ("tel ", "MPHONE"), ("email ", "MEMAIL"),
          ("visa to be collected at ", "MVISA"), ("gender ", "GENDER"), ("address ", "MADDR"), ("original nationality ", "NAT0")]
    parts = random.sample(vi if lang == "vi" else en, random.randint(5, 11))
    if random.random() < 0.6:
        parts.sort(key=(vi if lang == "vi" else en).index)
    lead = random.choice(["Đoàn gồm có: ", "Thành phần đoàn: ", ""] if lang == "vi" else ["The delegation consists of: ", "Members: ", ""])
    page.add(lead)
    for i, p in enumerate(people):
        page.start()
        page.add(random.choice(["ông ", "bà ", "Ông ", "Bà ", ""] if lang == "vi" else ["Mr. ", "Ms. ", ""]))
        page.add(p["NAME"], "NAME")
        for word, key in parts:
            page.add(", " + word)
            page.add(p[key], key)
        page.add(random.choice(["; ", ". "]) if i < len(people) - 1 else ".")
        if random.random() < 0.5:
            page.line()
    page.line()


def filler(kind: str, country: tuple, lang: str, domain: str) -> str:
    if kind == "digits":
        return "".join(random.choice("0123456789") for _ in range(random.randint(6, 12)))
    if kind == "web":
        return "www." + domain
    if kind == "gear":
        return random.choice(["02 máy quay, 01 flycam, 03 chân máy", "máy ảnh, đèn, micro không dây"] if lang == "vi" else ["2 cameras, 1 drone, tripods", "cameras, lights, wireless microphones"])
    if kind == "plan":
        when = f"{random.choice(['tháng ', 'quý ', 'đầu năm '] if lang == 'vi' else ['in ', 'Q', 'early '])}{random.choice([str(random.randint(1, 12)).zfill(2) + '/', random.choice(['II', 'III', 'IV']) + (' năm ' if lang == 'vi' else ' '), MONTH[random.randrange(12)] + ' '])}{random.randint(2026, 2028)}"
        return random.choice(["Phát trên hệ thống {a} {w}", "Đăng trên {a}, {w}", "Phát sóng {w}"] if lang == "vi" else ["Broadcast on {a} {w}", "To be published by {a}, {w}"]).format(a=random.choice(REAL), w=when)
    if kind == "question":
        return random.choice(["Lộ trình phát triển của {t} ra sao?", "Vì sao chọn {t}", "Tác động của {t} tới người dân", "Về {t}"] if lang == "vi" else ["What is the future of {t}?", "On {t}", "How does {t} affect local people?"]).format(t=topic(lang))
    if kind == "contact":
        who = human(random.choice([COUNTRIES[-1], country]))
        return f"{who}, {phone(COUNTRIES[-1])}" + (f", {email(who, domain)}" if random.random() < 0.6 else "")
    return random.choice(["Về {t}.", "Phát sóng trong chương trình về {t}."]).format(t=topic(lang)) if lang == "vi" else f"On {topic(lang)}."


def make() -> dict:
    """Một tờ khai ngẫu nhiên cùng nhãn."""
    style = random.choice(["both", "both", "vi", "en"])
    lang = {"vi": "vi", "en": "en"}.get(style) or random.choice(["vi", "vi", "en"])
    page = Page(random.choice([0, 0, 0.004, 0.01, 0.02]))
    country = random.choice(COUNTRIES[:-1])
    agency = random.choice(MEDIA).format(c=random.choice([country[0], country[1]]), p=random.choice(BRAND), n=random.randint(2, 99)) if random.random() < 0.7 else random.choice(REAL)
    domain = (slug(agency)[:random.randint(4, 14)] or "press") + random.choice([".com", ".org", ".co." + country[3].lower(), "." + country[3].lower(), ".tv", ".net", ".news"])
    office, colon = address(country), random.choice(COLON)
    card = random.random() < 0.08  # đơn xin cấp, gia hạn thẻ phóng viên thường trú: không có danh sách đoàn
    show_top = lambda: random.random() < 0.85

    if random.random() < 0.6:
        page.add(agency.upper() if random.random() < 0.6 else agency, None)
        page.line()
    if random.random() < 0.5:
        page.add(random.choice(["(Tên cơ quan báo chí nước ngoài)", "(Name of the foreign media organisation)", "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nĐộc lập - Tự do - Hạnh phúc", "Mẫu số 01/BC-BNG"]))
        page.line()
    if random.random() < 0.2:
        page.add(random.choice(["Số: ", "No.: ", "Số công văn: "]))
        page.add(f"{random.randint(1, 999)}/{random.choice(['CV', 'BC', 'TTX', slug(agency)[:4].upper() or 'PR'])}" + random.choice(["", f"-{random.randint(2026, 2028)}"]), "NUMBER")
        page.line()
    sign_top = random.random() < 0.65
    signed = show(day(2026, 2028), lang)

    def signing() -> None:
        page.add(random.choice([pick(country[5]), "Hà Nội", ""]))
        page.add(random.choice([", ", ", ngày " if lang == "vi" else ", ", " "]) if not signed.startswith("ngày") else ", ")
        page.add(signed, "SIGNDATE")
        page.line()
        if random.random() < 0.3:
            page.add("(dd/mm/yyyy)")
            page.line()

    if sign_top and random.random() < 0.4:
        signing()
        sign_top = None
    title_vi = random.choice(["ĐƠN ĐỀ NGHỊ HOẠT ĐỘNG BÁO CHÍ TẠI VIỆT NAM", "ĐƠN ĐỀ NGHỊ CHO PHÉP PHÓNG VIÊN NƯỚC NGOÀI HOẠT ĐỘNG TẠI VIỆT NAM", "TỜ KHAI HOẠT ĐỘNG BÁO CHÍ", "ĐƠN XIN PHÉP HOẠT ĐỘNG BÁO CHÍ"])
    title_en = random.choice(["REQUEST FORM FOR JOURNALISTIC ACTIVITIES IN VIETNAM", "APPLICATION FOR PRESS ACTIVITIES IN VIETNAM", "REQUEST FOR FILMING PERMISSION IN VIETNAM"])
    if card:
        title_vi = random.choice(["ĐƠN ĐỀ NGHỊ GIA HẠN THẺ PHÓNG VIÊN NƯỚC NGOÀI", "ĐƠN ĐỀ NGHỊ CẤP THẺ PHÓNG VIÊN THƯỜNG TRÚ", "ĐƠN ĐỀ NGHỊ CẤP LẠI THẺ PHÓNG VIÊN"])
        title_en = random.choice(["APPLICATION FOR EXTENSION OF PRESS CARD", "APPLICATION FOR FOREIGN CORRESPONDENT CARD"])
    if style != "en":
        page.add(title_vi, "TITLE")
        page.line()
    if style != "vi":
        page.add(title_en, "TITLE" if style == "en" else None)
        page.line()
    if sign_top:
        signing()
    if random.random() < 0.7:
        page.add("Kính gửi: Bộ Ngoại giao nước Cộng hòa xã hội chủ nghĩa Việt Nam" if style != "en" else "To: The Ministry of Foreign Affairs, Socialist Republic of Vietnam")
        page.line()
        if style == "both":
            page.add("To: The Ministry of Foreign Affairs of the S.R. Vietnam")
            page.line()

    top = [("AGENCY", agency), ("ADDRESS", office)]
    if random.random() < 0.3:
        top.append(("COUNTRY", country[0 if lang == "vi" else 1]))
    contacts = [("PHONE", phone(country)), ("FAX", phone(country)), ("EMAIL", email("info desk", domain))]
    for key, value in top:
        if key == "AGENCY" or show_top():
            field(page, key, value if random.random() < 0.96 else None, style, colon)
            page.line()
    split = random.random() < 0.5
    for j, (key, value) in enumerate(contacts):
        if show_top():
            field(page, key, value if random.random() < 0.94 else None, style, colon)
            page.line() if split or j == 2 or random.random() < 0.4 else page.add(random.choice(["  ", " ", " | ", "; "]))
    page.line()
    if random.random() < 0.25:
        vi, en, kind = random.choice(EXTRA)
        page.add(caption((vi, en), style) + colon + filler(kind, country, lang, domain))
        page.line()

    def programme() -> None:
        if random.random() < 0.75:
            page.add(random.choice(["II. ", "2. ", "B. ", ""]) + {"vi": "Chương trình hoạt động báo chí:", "en": "Tentative programme:", "both": "Chương trình hoạt động báo chí/Tentative programme:"}[style])
            page.line()
        places = random.sample(PROVINCES, random.randint(1, 4))
        where = ", ".join(random.choice(["", "", "tỉnh ", "TP. "]) + p if lang == "vi" else p + random.choice(["", "", " city", " province"]) for p in places)
        acts, spots, topics = (ACT_VI, PLACE_VI, [topic(lang) for _ in range(8)]) if lang == "vi" else (ACT_EN, PLACE_EN, [topic(lang) for _ in range(8)])
        content = random.choice([", ", "; ", ". "]).join(random.choice(acts).format(x=random.choice(spots + topics)) + random.choice(["", f" ở {random.choice(places)}" if lang == "vi" else f" in {random.choice(places)}"])
                                                       for _ in range(random.randint(1, 4))) + random.choice(["", "."])
        purpose = (random.choice(["Làm phóng sự về {t}", "Đưa tin {t}", "Đưa tin về {t}", "Quay phim về {t}", "Giới thiệu {t} tới khán giả quốc tế", "Thực hiện phim tài liệu về {t}"]).format(t=random.choice(topics)) if lang == "vi"
                   else random.choice(["Documentary on {t}", "News coverage of {t}", "Feature story about {t}"]).format(t=random.choice(topics))) + random.choice(["", "."])
        # mục đích và nội dung hay mở bằng cùng loại câu; có lúc đổi câu cho nhau để model nhìn nhãn in trên tờ chứ không đoán theo động từ
        if random.random() < 0.3:
            purpose = random.choice(acts).format(x=random.choice(spots + topics))
        if random.random() < 0.3:
            content = random.choice(["Tìm hiểu {t}", "Ghi nhận {t}", "Chụp ảnh phóng sự về {t}", "Đưa tin về {t}, gặp gỡ người dân", "Làm phim về {t}"] if lang == "vi"
                                    else ["Documentary filming on {t}", "Photo story on {t}", "Research on {t} and interviews with experts"]).format(t=random.choice(topics)) + random.choice(["", "."])
        rows = [("PURPOSE", purpose, 0.8), ("CONTENT", content, 0.95), ("TIME", period(lang), 0.95), ("LOCATION", where + random.choice(["", "."]), 0.95),
                ("HOST", random.choice(HOST_VI if lang == "vi" else HOST_EN).format(p=random.choice(PROVINCES)), 0.55), ("VISA", random.choice(MISSION)[0 if lang == "vi" else 1].format(c=country[0], t=pick(country[5])), 0.12)]
        rows = [(k, v) for k, v, p in rows if random.random() < p]
        extras = [(None, e) for e in random.sample(EXTRA, random.choice([0, 1, 2, 2]))]
        for e in extras:
            rows.insert(random.randint(0, len(rows)), e)
        if random.random() < 0.3:
            random.shuffle(rows)
        number = random.random() < 0.7
        if random.random() < 0.1 and lang == "vi":  # viết liền thành đoạn
            words = {"PURPOSE": "Mục đích là ", "CONTENT": "Nội dung: ", "TIME": "Thời gian ", "LOCATION": "Địa điểm: ", "HOST": "Đơn vị đón tiếp là ", "VISA": "Nơi nhận thị thực: "}
            for key, value in rows:
                if key:
                    page.add(words[key])
                    page.add(value.rstrip("."), key)
                    page.add(". ")
            page.line()
            return
        for i, (key, value) in enumerate(rows, 1):
            page.add(f"{i}. " if number else random.choice(["", "- "]))
            if key is None:
                vi, en, kind = value
                page.add(caption((vi, en), style) + colon + filler(kind, country, lang, domain))
            else:
                if key == "CONTENT" and random.random() < 0.15:
                    page.add(caption(key, style) + colon)
                    page.line()
                    page.add(value, key)
                else:
                    field(page, key, value if random.random() < 0.95 else None, style, colon)
            page.line()

    def delegation() -> None:
        if card:
            return
        if random.random() < 0.8:
            page.add(random.choice(["I. ", "1. ", "A. ", ""]) + {"vi": random.choice(["Thông tin về đoàn phóng viên:", "Danh sách đoàn phóng viên:", "Thành viên đoàn:"]), "en": "Details of media delegation:",
                                                                 "both": "Thông tin về đoàn phóng viên/Details of media delegation:"}[style])
            page.line()
        count = random.choice([1, 1, 2, 2, 3, 3, 4, 5, 6, 8, 11])
        lead = random.randrange(count) if random.random() < 0.2 else 0
        people = [person(country, lang, domain, office, i == lead and random.random() < 0.8) for i in range(count)]
        keep = {k: k == "NAME" or random.random() < 0.88 for k in MEMBER}
        kind = random.random()
        if kind < 0.62:
            people_blocks(page, people, style, keep)
        elif kind < 0.9:
            people_table(page, people, style, keep)
        else:
            people_prose(page, people[:5], lang)

    def equipment() -> None:
        page.add(random.choice(["III. ", "3. ", "C. ", ""]) + {"vi": random.choice(["Danh mục phương tiện kỹ thuật, nghiệp vụ mang vào Việt Nam:", "Thiết bị mang theo:"]), "en": "List of technical equipment brought into Vietnam:",
                                                               "both": "Danh mục phương tiện kỹ thuật/List of technical equipment:"}[style])
        page.line()
        for i in range(1, random.randint(2, 6)):
            page.add(random.choice([f"{i}. ", "- ", f"{i} | "]) + gear())
            page.line()

    def host() -> None:
        """Mục cơ quan hướng dẫn báo chí tại Việt Nam: chỉ lấy tên, địa chỉ và điện thoại ở đây là của cơ quan ấy."""
        name = random.choice(HOST_VI if lang == "vi" else HOST_EN).format(p=random.choice(PROVINCES))
        head = {"vi": "Cơ quan hướng dẫn báo chí tại Việt Nam (nếu có):", "en": "Press guidance agency in Vietnam (if any):", "both": "Cơ quan hướng dẫn báo chí tại Việt Nam/Press guidance agency in Vietnam (if any):"}[style]
        page.add(random.choice(["IV. ", "4. ", "D. ", "III. ", ""]) + head)
        if random.random() < 0.15:
            page.add(random.choice([" Không", " Không có", " None", ""]))
            page.line()
            return
        page.line()
        number = random.random() < 0.7
        page.add("1. " if number else "")
        page.add({"vi": "Tên cơ quan", "en": "Name of agency", "both": "Tên cơ quan/Name of agency"}[style] + colon)
        page.add(name, "HOST")
        page.line()
        vn = COUNTRIES[-1]
        rows = [("ADDRESS", f"Số {random.randint(1, 200)} {random.choice(WORD)}, {random.choice(['Hoàn Kiếm', 'Ba Đình', 'Hải Châu', 'Quận 1', 'Ninh Kiều'])}, {random.choice(PROVINCES)}"),
                ("PHONE", phone(vn)), ("FAX", phone(vn)), ("EMAIL", email("van phong", random.choice(["mofa.gov.vn", "hanoi.gov.vn", "danang.gov.vn"])))]
        for i, (key, value) in enumerate([x for x in rows if random.random() < 0.7], 2):
            page.add((f"{i}. " if number else "") + caption(key, style) + colon + value)
            page.line()

    order = [delegation, programme] if random.random() < 0.88 else [programme, delegation]
    if random.random() < 0.35:
        order.append(equipment)
    if random.random() < 0.35:
        order.append(host)
    for part in order:
        part()
        if random.random() < 0.15:
            page.add(str(random.randint(1, 6)))
            page.line()
    if random.random() < 0.4:
        page.add("Chúng tôi cam kết tuân thủ pháp luật Việt Nam." if style != "en" else "We undertake to comply with the laws of Vietnam.")
        page.line()
    if sign_top is False:
        signing()
    page.add({"vi": random.choice(["ĐẠI DIỆN CƠ QUAN BÁO CHÍ", "NGƯỜI LÀM ĐƠN", "Đại diện hãng"]), "en": random.choice(["Representative of the organisation", "Applicant", "Signature"]),
              "both": "ĐẠI DIỆN CƠ QUAN BÁO CHÍ/Representative of the media organisation"}[style])
    page.line()
    if random.random() < 0.7:
        page.add(random.choice(["(Ký tên, đóng dấu)", "(Signature and seal)", "(Ký, ghi rõ họ tên)"]))
        page.line()
    if random.random() < 0.9:
        if random.random() < 0.25:
            page.add(random.choice(["Trưởng ban Quốc tế", "Bureau Chief", "Managing Editor", "Giám đốc"]))
            page.line()
        page.add(human(country), "SIGNER")
        page.line()
    if random.random() < 0.05:  # tệp dán chữ dính thành dòng dài
        page.text = "".join(" " if c == "\n" and random.random() < 0.9 else c for c in page.text)
    wrap(page, random.choice([58, 70, 85, 100, 130, 1000]))
    return {"text": page.text, "spans": page.spans, "starts": page.starts}


if __name__ == "__main__":
    for _ in range(int(sys.argv[1]) if len(sys.argv) > 1 else 2):
        form = make()
        print(form["text"])
        print([(form["text"][a:b], k, new) for a, b, k, new in form["spans"]], len(form["starts"]), "người\n" + "=" * 60)
