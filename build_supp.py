"""건강식품(건강기능식품) 종류별 '많이 찾는 제품' → web/data/supp_cats.json

1) 식품안전나라 I0030(품목제조신고)에서 종류 키워드로 제품을 모두 받고
2) 핵심 성분(비타민D·EPA및DHA·프로바이오틱스 수 …) 표시량을 라벨에서 뽑은 뒤
3) 네이버 블로그+카페 '제품명 후기' 글 수(build_popularity.py와 같은 추정)로 줄 세워 상위만 남긴다.
   원료·반제품(혼합유산균 분말 등)은 후기 글이 없어서 자연히 빠진다.
키: FOODSAFETY_API_KEY(환경변수/레지스트리, supp.py가 읽음), NAVER_CLIENT_ID/SECRET(.dev.vars)
  python build_supp.py            # 월 1회쯤 (네이버 호출 수천 번, 0.12초 간격)
  python build_supp.py vitd lutein  # 일부 종류만 다시
  python build_supp.py --meta       # 제품은 그대로, 요약·주의 문구만 갱신
"""
import datetime, json, os, re, sys, time, urllib.parse

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import supp  # noqa: E402  (I0030 호출·캐시·라벨 파서)
from build_popularity import keys, estimate  # noqa: E402

OUT = os.path.join(ROOT, "web", "data", "supp_cats.json")
TOP = 8          # 종류마다 카드로 보여줄 제품 수
CAND = 30        # 블로그 글 수 상위 몇 개까지 카페 글 수를 더해 최종 순위를 낼지

# 요약·주의 문구는 식약처 고시 기능성·섭취 시 주의사항을 옮긴 것(효능 단정·추천 아님)
CATS = [
    dict(id="vitd", title="비타민D", q=["비타민D", "비타민 D"], key=r"비타민\s*D", unit="μg",
         aliases=["비타민d", "비타민디", "비타민d3", "vitamin d"],
         summary="식약처가 인정한 기능성은 '칼슘과 인이 흡수되고 이용되는데 필요', '뼈의 형성과 유지에 필요', '골다공증 발생 위험 감소에 도움'이에요.",
         points=["제품마다 1일 함량이 10μg(400IU)부터 100μg(4,000IU)까지 크게 달라요. 1μg = 40IU예요.",
                 "종합비타민·칼슘제에도 비타민D가 들어 있는 경우가 많아, 같이 먹으면 합쳐서 계산해야 해요."],
         cautions="성인 하루 상한섭취량은 100μg(4,000IU)이에요. 여러 제품을 같이 먹을 때 합계를 확인하고, 질환이 있거나 약을 먹고 있다면 약사·의사와 상담하세요."),
    dict(id="omega3", title="오메가3", q=["오메가3", "오메가-3", "알티지"], key=r"EPA.{0,8}DHA", unit="mg",
         aliases=["오메가", "omega3", "rtg오메가3", "알티지오메가3", "epa", "dha"],
         summary="식약처 기능성(EPA 및 DHA 함유 유지)은 '혈중 중성지질 개선·혈행 개선에 도움', '건조한 눈을 개선하여 눈 건강에 도움', '기억력 개선에 도움'이에요.",
         points=["비교 기준은 캡슐 무게가 아니라 'EPA 및 DHA 합' 1일 함량이에요. 고시 섭취량은 0.5~2g이에요.",
                 "rTG·TG·EE는 원료 형태 차이로, 라벨의 EPA·DHA 합이 같으면 표시 함량은 같아요."],
         cautions="고시된 주의사항: 의약품(항응고제·항혈소판제·혈압약 등) 복용 시 섭취에 주의하세요. 수술 전후에는 의사와 상담하세요."),
    dict(id="probiotic", title="유산균(프로바이오틱스)", q=["유산균", "프로바이오틱스"], key=r"프로바이오틱스\s*수|유산균\s*수", unit="CFU",
         aliases=["유산균", "프로바이오틱스", "장건강", "락토바실러스", "생유산균"],
         summary="식약처 기능성은 '유산균 증식 및 유해균 억제에 도움', '배변활동 원활에 도움', '장 건강에 도움'이에요.",
         points=["고시 1일 섭취량은 1억~100억 CFU예요. 숫자가 크다고 효과가 비례한다는 뜻은 아니에요.",
                 "균 종류(락토바실러스·비피도박테리움 등)와 보관 방법(냉장/실온)이 제품마다 달라요."],
         cautions="고시된 주의사항: 이상사례가 생기면 섭취를 중단하고 전문가와 상담하세요. 면역이 많이 떨어진 사람은 먹기 전에 의사와 상담하세요."),
    dict(id="lutein", title="루테인(눈)", q=["루테인"], key=r"루테인", unit="mg",
         aliases=["루테인", "눈영양제", "눈 영양제", "루테인지아잔틴", "마리골드"],
         summary="식약처 기능성(마리골드꽃추출물)은 '노화로 인해 감소될 수 있는 황반색소밀도를 유지하여 눈 건강에 도움'이에요.",
         points=["고시 1일 섭취량은 루테인 10~20mg이에요. 지아잔틴·비타민A가 함께 든 복합 제품도 많아요.",
                 "비타민A가 든 제품을 종합비타민과 같이 먹으면 비타민A가 겹칠 수 있어요."],
         cautions="고시된 주의사항: 흡연자는 섭취에 주의하고, 과다 섭취 시 일시적으로 피부가 황색으로 변할 수 있어요."),
    dict(id="magnesium", title="마그네슘", q=["마그네슘"], key=r"마그네슘", unit="mg",
         aliases=["마그네슘", "magnesium", "눈떨림"],
         summary="식약처 기능성은 '에너지 이용에 필요', '신경과 근육 기능 유지에 필요'예요.",
         points=["산화마그네슘·구연산마그네슘 등 원료가 달라도 라벨의 '마그네슘' 표시량으로 비교하면 돼요.",
                 "종합비타민·칼슘마그네슘 복합제에도 들어 있어 겹치기 쉬워요."],
         cautions="보충제로 먹는 마그네슘의 성인 하루 상한은 350mg이에요. 많이 먹으면 설사가 날 수 있고, 신장 질환이 있으면 상담하세요. 일부 항생제·골다공증약과는 시간 간격을 두라고 안내돼요."),
    dict(id="multi", title="종합비타민", q=["멀티비타민", "종합비타민", "멀티 비타민"], key=None, unit="",
         aliases=["종합비타민", "멀티비타민", "비타민", "멀티", "종비"],
         summary="여러 비타민·무기질을 한 번에 담은 제품이에요. 들어 있는 성분마다 식약처가 정한 기능성이 따로 있어요.",
         points=["성분 가짓수보다 내가 따로 먹는 영양제와 겹치는 성분(비타민D·A·아연·철 등)이 있는지가 중요해요.",
                 "'내 약통'에 담으면 다른 영양제·약과 겹치는 성분과 상한 초과를 확인할 수 있어요."],
         cautions="비타민A·D·철·아연처럼 상한이 있는 성분은 여러 제품을 같이 먹으면 넘칠 수 있어요. 임신 중이거나 약을 먹고 있다면 약사와 상담하세요."),
    dict(id="vitc", title="비타민C", q=["비타민C", "비타민 C"], key=r"비타민\s*C", unit="mg",
         aliases=["비타민c", "비타민씨", "vitamin c"],
         summary="식약처 기능성은 '결합조직 형성과 기능유지에 필요', '철의 흡수에 필요', '유해산소로부터 세포를 보호하는데 필요'예요.",
         points=["1일 함량이 100mg대부터 1,000mg 이상까지 다양해요. 성인 권장섭취량은 100mg이에요.",
                 "가루·정제·츄어블 등 제형 차이가 커요."],
         cautions="성인 하루 상한섭취량은 2,000mg이에요. 많이 먹으면 속쓰림·설사가 날 수 있어요."),
    dict(id="milk", title="밀크씨슬(간)", q=["밀크씨슬", "밀크시슬"], key=r"실리마린", unit="mg",
         aliases=["밀크씨슬", "밀크시슬", "실리마린", "밀크씨슬영양제"],
         summary="식약처 기능성(밀크씨슬 추출물)은 '간 건강에 도움을 줄 수 있음'이에요.",
         points=["고시 1일 섭취량은 실리마린 130mg이라 제품 대부분이 같은 함량이에요.",
                 "차이는 같이 넣은 비타민B군 등 부원료와 정제 크기·가격이에요.",
                 "실리마린은 약국 일반의약품(간장약)으로 허가된 제품도 있어요. '숙취해소제·간장약'에서 볼 수 있어요."],
         cautions="고시된 주의사항: 알레르기 체질(특히 국화과 식물)은 주의하세요. 간 질환이 있거나 약을 먹고 있다면 의사·약사와 상담하세요."),
    dict(id="ginseng", title="홍삼", q=["홍삼"], key=r"진세노사이드", unit="mg",
         aliases=["홍삼", "홍삼정", "홍삼스틱", "인삼", "진세노사이드"],
         summary="식약처 기능성은 '면역력 증진', '피로개선', '혈소판 응집억제를 통한 혈액흐름', '기억력 개선', '항산화', '갱년기 여성 건강'에 도움이에요(제품마다 인정 범위가 달라요).",
         points=["비교 기준은 '진세노사이드 Rg1, Rb1 및 Rg3의 합' 1일 함량이에요. 고시 섭취량은 2.4~80mg이에요.",
                 "스틱·농축액·정제 등 형태와 1회 양이 제품마다 달라요."],
         cautions="고시된 주의사항: 당뇨약·항응고제를 먹고 있다면 섭취에 주의하세요. 이상사례가 생기면 섭취를 중단하세요."),
]

# 알기 쉽게: 종류마다 사람들이 헷갈려 하는 차이를 문답으로(일반적인 사실 설명, 효과 단정·추천 아님)
GUIDE = {
    "vitd": [
        ("D3와 D2는 뭐가 달라요?", "D3(콜레칼시페롤)는 사람 피부가 햇빛을 받아 만드는 것과 같은 형태이고, D2(에르고칼시페롤)는 버섯·효모 같은 식물성 원료에서 나와요. 혈중 농도를 더 오래 유지한다는 연구가 많아 시중 제품은 대부분 D3예요."),
        ("IU와 μg는 어떻게 바꿔 봐요?", "비타민D는 1μg = 40IU예요. 1,000IU = 25μg, 2,000IU = 50μg이에요. 라벨마다 단위가 달라서 여기서는 둘 다 적어 뒀어요."),
        ("언제 먹는 게 좋아요?", "비타민D는 기름에 녹는(지용성) 비타민이라 기름기 있는 식사와 함께 먹을 때 흡수가 잘 된다고 알려져 있어요. 시간대보다 매일 꾸준히가 더 중요하다고 해요."),
        ("비타민K2가 같이 든 건 뭐예요?", "K2는 칼슘이 뼈 쪽으로 쓰이도록 돕는 역할로 함께 넣는 경우가 많아요. 다만 와파린 같은 혈액응고 관련 약을 먹는 사람은 비타민K가 약 효과에 영향을 줄 수 있어 먼저 상담해야 해요."),
    ],
    "omega3": [
        ("rTG 오메가3는 일반 오메가3와 뭐가 달라요?", "생선 기름의 원래 모양은 TG(트리글리세라이드)형이에요. EPA·DHA 농도를 높이려고 정제하면 EE(에틸에스터)형이 되는데, 이걸 다시 원래 TG 모양으로 되돌린 게 rTG(재에스터화 TG)예요. rTG는 농도가 높고 EE보다 흡수가 잘 된다는 연구가 있지만 값이 더 비싸요. 어떤 형태든 먼저 하루 'EPA 및 DHA 합' 함량을 비교해 보세요."),
        ("'식물성' 오메가3는 뭐예요?", "생선 대신 미세조류(알지)에서 뽑은 오메가3예요. DHA 위주이고 생선 비린내가 적어 채식하는 사람도 먹을 수 있어요. 같은 무게면 EPA가 적은 제품이 많아요."),
        ("'초임계'는 뭐예요?", "원료에서 기름을 뽑는 방식 이름이에요(고압 이산화탄소로 추출). 용매를 덜 쓰는 방식이라고 홍보하지만, 비교 기준은 역시 EPA·DHA 함량이에요."),
        ("비린 트림이 올라와요", "후기에서 자주 나오는 불편이에요. 식사 직후에 먹거나 작은 캡슐 제품을 고르는 사람이 많아요. 기름이라 개봉 후엔 빛·열을 피해 보관하는 게 좋아요."),
    ],
    "probiotic": [
        ("프로·프리·신·포스트바이오틱스는 뭐가 달라요?", "프로바이오틱스는 살아 있는 유익균, 프리바이오틱스는 유익균의 먹이(프락토올리고당·식이섬유 등), 신바이오틱스는 둘을 함께 넣은 것, 포스트바이오틱스는 균이 만든 물질이나 열처리한 균(사균)이에요."),
        ("유산균 종류는 왜 이렇게 많아요?", "크게 락토바실러스(주로 소장), 비피도박테리움(비피더스, 주로 대장), 스트렙토코커스 등으로 나뉘고, 그 아래 '람노서스 GG'처럼 균주 이름까지 있어요. 균주마다 연구된 내용이 달라서, 피부·체지방·질 건강처럼 특정 기능성은 그 균주로 따로 인정받은 제품에만 표시돼요. 라벨의 '기능성' 문구를 확인하세요."),
        ("'100억 투입'과 '100억 보장'은 달라요?", "투입 균수는 만들 때 넣은 양, 보장 균수는 유통기한까지 살아 있다고 보장하는 양이에요. 식약처 표시량은 보장 균수 기준이라 여기 적힌 숫자도 보장 균수예요. 고시 1일 섭취량은 1억~100억 CFU예요."),
        ("냉장 보관·장용성 캡슐은 뭐예요?", "유산균은 열·습기에 약해서 냉장 제품이 있고, 실온 제품은 코팅·포장으로 버티게 만든 거예요. 장용성 캡슐은 위산에 덜 녹고 장에서 녹도록 만든 캡슐이에요. 제품 라벨의 보관 방법을 따르세요."),
        ("항생제 먹을 때는요?", "항생제가 유산균도 줄일 수 있어서, 같이 먹을 때는 시간 간격을 두라고 안내하는 경우가 많아요. 약사에게 물어보세요."),
    ],
    "lutein": [
        ("루테인과 지아잔틴은 뭐가 달라요?", "둘 다 눈의 황반에 있는 노란 색소예요. 지아잔틴은 황반 한가운데에 더 많이 있어요. 둘을 함께 넣은 '루테인지아잔틴' 제품도 황반색소밀도 유지 기능성으로 신고돼요."),
        ("아스타잔틴은 루테인이랑 같은 거예요?", "아니요. 아스타잔틴은 헤마토코쿠스라는 미세조류 추출물로, 식약처 기능성은 '눈의 피로도 개선에 도움'이에요. 루테인(황반색소밀도 유지)과는 기능성이 달라요."),
        ("언제 먹어요?", "루테인도 기름에 녹는 성분이라 식사와 함께 먹을 때 흡수가 잘 된다고 알려져 있어요."),
    ],
    "magnesium": [
        ("산화마그네슘과 구연산마그네슘은 뭐가 달라요?", "산화마그네슘은 한 알에 마그네슘을 많이 담을 수 있고 값이 싸지만, 흡수율이 상대적으로 낮고 설사가 잦다는 얘기가 있어요. 구연산·젖산 등 다른 원료는 흡수가 잘 된다고 알려졌지만 한 알 함량이 낮아 여러 알 먹는 경우가 많아요. 결국 라벨의 '마그네슘' 1일 표시량으로 비교하면 돼요."),
        ("칼슘·마그네슘이 같이 든 건요?", "뼈 건강 쪽으로 칼슘·마그네슘·비타민D를 묶은 제품이 많아요. 따로 먹는 마그네슘·비타민D와 겹치는지 '내 약통'에서 확인해 보세요."),
        ("눈떨림에 먹는다던데요?", "후기에서 자주 나오는 이야기지만 눈떨림의 원인은 다양해요. 계속되면 진료를 받아 보세요."),
    ],
    "multi": [
        ("남성용·여성용은 뭐가 달라요?", "여성용은 철분·엽산을 넣은 경우가 많고, 남성용은 철분을 빼거나 아연·셀레늄을 더 넣는 식이에요. 성분표를 보면 차이가 바로 보여요."),
        ("'이중제형'·'서방형'은 뭐예요?", "이중제형은 성분을 두 층으로 나눠 서로 덜 부딪히게 만든 것, 서방형은 천천히 녹도록 만든 정제예요. 성분 함량 자체가 달라지는 건 아니에요."),
        ("먹고 나면 소변이 노래져요", "비타민B2(리보플라빈) 때문에 생기는 흔한 현상이에요. 몸에 쓰이고 남은 양이 빠져나오는 거라 걱정할 일은 아니라고 알려져 있어요."),
        ("'활성형 비타민B'는 뭐예요?", "몸에서 바로 쓰이는 형태로 만든 비타민B(예: 메틸코발라민, 벤포티아민)예요. 고함량 비타민B 제품에서 자주 내세우는 점이에요."),
    ],
    "vitc": [
        ("리포좀 비타민C는 뭐가 달라요?", "비타민C를 지방 막(리포좀)으로 감싸 흡수를 높였다고 홍보하는 제품이에요. 일반 비타민C와 비교한 연구는 아직 많지 않고 값은 더 비싸요."),
        ("'영국산'·'DSM' 표시는 뭐예요?", "원료(아스코르브산)를 만든 나라나 회사를 적은 거예요. 성분 자체는 같은 비타민C예요."),
        ("지속형(서방형)은요?", "천천히 녹도록 만든 정제라 위에 부담이 덜하다고 홍보돼요. 하루 함량으로 비교하면 돼요."),
        ("많이 먹어도 돼요?", "성인 상한섭취량은 하루 2,000mg이에요. 많이 먹으면 속쓰림·설사가 날 수 있고, 신장결석이 있던 사람은 상담하세요."),
    ],
    "milk": [
        ("제품마다 실리마린이 다 130mg이에요", "식약처 고시 1일 섭취량이 실리마린 130mg이라 대부분 같아요. 차이는 함께 넣은 비타민B군·아연 같은 부원료와 정제 크기, 가격이에요."),
        ("약국 실리마린(간장약)과는 뭐가 달라요?", "같은 성분이지만 의약품은 효능·효과로 허가받은 약이고, 건강기능식품은 '간 건강에 도움' 기능성으로 신고된 식품이에요. 의약품은 1회 함량이 더 높은 경우가 많아요."),
        ("술 마시기 전에 먹으면 돼요?", "숙취 해소 기능성으로 인정된 건 아니에요. 간 건강에 도움을 줄 수 있다는 기능성이에요."),
    ],
    "ginseng": [
        ("인삼·홍삼·흑삼은 뭐가 달라요?", "밭에서 캔 인삼(수삼)을 쪄서 말린 게 홍삼, 여러 번 찌고 말리기를 반복한 게 흑삼이에요. 찌는 과정에서 진세노사이드 구성(Rg3 등)이 달라져요."),
        ("'6년근'은 뭐예요?", "인삼을 밭에서 기른 기간이에요. 비교는 진세노사이드(Rg1+Rb1+Rg3 합) 1일 함량으로 하는 게 정확해요."),
        ("스틱·농축액·정은 뭐가 달라요?", "농축액(홍삼정)은 진하게 졸인 것, 스틱은 농축액을 물에 묽혀 1회분씩 나눈 것, 정·캡슐은 가루를 굳힌 거예요. 같은 값이면 1일 진세노사이드 함량을 비교해 보세요."),
        ("어린이 홍삼은요?", "어린이용은 1일 진세노사이드 함량이 낮고 맛을 달게 맞춘 경우가 많아요. 아이 나이에 맞는 섭취량을 라벨에서 확인하세요."),
    ],
}

RAW = re.compile(r"원료|혼합유산균|\d+종\s*혼합|분말$|농축액\(|추출물$|\(N\)$|^\d+종|수출")
# 사람들이 실제로 찾는 소비자 브랜드(제품명 앞머리에 붙는 이름). 이 이름이 든 제품만 후보로 삼는다.
# '알티지오메가'·'피부면역 유산균'처럼 일반명 제품은 그 말이 든 글이 다 잡혀 후기 수가 부풀려지므로 제외.
# (정규식, 화면에 쓸 브랜드명)
BRANDS = [
    (r"종근당건강|종근당", "종근당"), (r"락토핏", "종근당"), (r"프로메가", "종근당"), (r"고려은단", "고려은단"),
    (r"뉴트리원", "뉴트리원"), (r"여에스더|닥터에스더|에스더포뮬러", "에스더포뮬러"), (r"정관장|KGC", "정관장"),
    (r"광동", "광동"), (r"유한", "유한양행"), (r"대웅", "대웅제약"), (r"일양", "일양약품"), (r"안국", "안국건강"),
    (r"동국", "동국제약"), (r"한미", "한미"), (r"동아제약|동아비타|^(구)동아", "동아제약"), (r"일동", "일동"), (r"GC녹십자|녹십자", "GC녹십자"),
    (r"휴럼", "휴럼"), (r"뉴트리코어", "뉴트리코어"), (r"닥터린", "닥터린"), (r"솔가", "솔가"), (r"센트룸|Centrum", "센트룸"),
    (r"얼라이브", "얼라이브"), (r"뉴트리디데이", "뉴트리디데이"), (r"덴마크", "덴마크 유산균이야기"), (r"듀오락", "듀오락"),
    (r"비타민하우스", "비타민하우스"), (r"내츄럴플러스", "내츄럴플러스"), (r"세노비스", "세노비스"), (r"GNM|자연의품격", "GNM 자연의품격"),
    (r"에버콜라겐", "에버콜라겐"), (r"바이탈뷰티", "바이탈뷰티"), (r"\bhy\b|에치와이|한국야쿠르트", "hy"), (r"풀무원", "풀무원"),
    (r"비오비타", "일동 비오비타"), (r"지큐랩|GQ", "지큐랩"), (r"메디트리|meditree", "메디트리"), (r"셀렉스", "셀렉스"),
    (r"레모나|경남제약", "경남제약"), (r"일화", "일화"), (r"천호", "천호엔케어"), (r"한삼인", "한삼인"), (r"함소아", "함소아"),
    (r"CMG", "CMG제약"), (r"JW중외|jw중외", "JW중외제약"), (r"보령", "보령"), (r"삼진제약", "삼진제약"), (r"경동", "경동제약"),
    (r"대상웰라이프|뉴케어", "대상웰라이프"), (r"닥터블릿", "닥터블릿"), (r"익스트림", "익스트림"), (r"한국인삼공사", "정관장"),
    (r"참존", "참존"), (r"애터미", "애터미"), (r"뉴스킨", "뉴스킨"), (r"오쏘몰", "오쏘몰"), (r"뉴트리라이트", "뉴트리라이트"),
    (r"California Gold|캘리포니아골드", "캘리포니아골드"), (r"나우푸드|bNOWb", "나우푸드"), (r"블랙모어스", "블랙모어스"),
    (r"세븐틴|7EVEN", "세븐틴"), (r"마이프로틴", "마이프로틴"), (r"하루틴", "하루틴"), (r"바디닥터스|BODY DOCTORS", "바디닥터스"),
]
BRANDS = [(re.compile(rx, re.I), b) for rx, b in BRANDS]


def brand_of(name):
    """제품명 속 알려진 브랜드 → 브랜드명(없으면 None)."""
    for rx, b in BRANDS:
        if rx.search(name):
            return b
    return None


NUM = r"(\d[\d,]*(?:\.\d+)?)"


def key_amount(stdr, cat):
    """라벨에서 핵심 성분 1일 표시량 → (값, 단위표기)."""
    if not cat["key"]:
        return None
    for line in re.split(r"[\r\n]+|(?=\s[②③④⑤⑥⑦⑧⑨]|\s\(\d\)|\s\d[.)])", stdr or ""):
        head = line.split(":")[0] if ":" in line else line[:30]
        if not re.search(cat["key"], head, re.I) or "이하" in line.split(":")[-1][:12]:
            continue
        if cat["unit"] == "CFU":
            m = re.search(r"([\d,.]+)\s*억", line)
            if m:
                v = float(m.group(1).replace(",", ""))
            else:
                nums = [x.replace(",", "") for x in re.findall(r"\d[\d,.]*", line)]
                nums = [float(x.replace(".", "")) if x.count(".") > 1 else float(x) for x in nums if x.strip(".")]
                big = [n for n in nums if n >= 1e7]
                if not big:
                    continue
                v = max(big) / 1e8
            return (round(v, 2), "억 CFU")
        # 표시량( 다음 숫자 우선, 없으면 콜론 뒤 첫 숫자+단위
        m = re.search(r"표시량\s*\(?\s*" + NUM + r"\s*(mg|㎎|μg|㎍|ug|mcg|IU|g)?", line, re.I) \
            or re.search(r"[:：]\s*" + NUM + r"\s*(mg|㎎|μg|㎍|ug|mcg|IU|g)", line, re.I)
        if not m:
            m2 = re.search(r"\((mg|㎎|μg|㎍|ug|mcg)[^)]*\)\s*[:：].*?" + NUM, line)
            if not m2:
                continue
            u, v = m2.group(1), float(m2.group(2).replace(",", ""))
        else:
            v, u = float(m.group(1).replace(",", "")), (m.group(2) or "")
        u = u.lower()
        if cat["unit"] == "μg":
            if u == "iu":
                v = v / 40
            elif u in ("mg", "㎎"):
                v = v * 1000
        elif cat["unit"] == "mg":
            if u == "g":
                v = v * 1000
            elif u in ("μg", "㎍", "ug", "mcg"):
                v = v / 1000
        if v <= 0:
            continue
        return (round(v, 2), cat["unit"])
    return None


def rows_for(q):
    out, start = [], 1
    while True:
        url = f"{supp.BASE}/{supp.KEY}/I0030/json/{start}/{start + 999}/PRDLST_NM={urllib.parse.quote(q)}"
        d = supp._get(url, ttl=25 * 86400).get("I0030", {})
        rows = d.get("row") or []
        out += rows
        total = int(d.get("total_count") or 0)
        start += 1000
        if not rows or start > total or start > 6000:
            return out


def short_fn(t):
    t = re.sub(r"\[[^\]]*\]|\([가-하]\)|[①-⑳]|\d\)", " ", t or "")
    t = re.split(r"[\r\n]", t.strip())[0]
    return re.sub(r"\s+", " ", t).strip(" ,.;")[:70]


def search_name(n):
    return re.sub(r"\(.*?\)|\[.*?\]", "", n).strip()


def build(cat, cid, sec):
    seen, cands = set(), []
    for q in cat["q"]:
        for r in rows_for(q):
            name = (r.get("PRDLST_NM") or "").strip()
            nk = re.sub(r"\s+", "", search_name(name)).lower()
            if not name or nk in seen or RAW.search(name) or len(nk) < 3 or not brand_of(name):
                continue
            seen.add(nk)
            amt = key_amount(r.get("STDR_STND"), cat)
            nut = supp.parse_label(r.get("STDR_STND", ""))
            if cat["key"] and not amt:
                continue
            if not cat["key"] and len(nut) < 6:
                continue  # 종합비타민은 성분 6가지 이상만
            cands.append(dict(report_no=r.get("PRDLST_REPORT_NO"), name=name, company=r.get("BSSH_NM", ""),
                              intake=(r.get("NTK_MTHD") or "").strip()[:80], function=short_fn(r.get("PRIMARY_FNCLTY")),
                              key=amt, nutrients=nut))
    if "--dry" in sys.argv:
        print(cat["id"], len(cands), [x["name"] for x in cands[:40]])
        return []
    # 1단계: 블로그 글 수로 전부 재고 → 2단계: 상위만 카페 글 수까지 더해 최종 순위
    def est(kind, x):
        try:
            return estimate(cid, sec, kind, search_name(x["name"]))
        except Exception as e:
            print("ERR", x["name"], e, flush=True)
            return 0
        finally:
            time.sleep(0.11)
    for x in cands:
        x["reviews"] = est("blog", x)
    cands.sort(key=lambda x: -x["reviews"])
    cands = cands[:CAND]
    for x in cands:
        x["reviews"] += est("cafearticle", x)
    cands.sort(key=lambda x: -x["reviews"])
    top, per = [], {}
    for x in cands:  # 같은 브랜드는 2개까지(다양한 브랜드가 보이게)
        b = brand_of(x["name"])
        if x["reviews"] < 30 or per.get(b, 0) >= 2:
            continue
        per[b] = per.get(b, 0) + 1
        x["brand"] = b
        top.append(x)
        if len(top) >= TOP:
            break
    print(cat["id"], len(seen), "→", [(x["name"], x["reviews"], x["key"]) for x in top], flush=True)
    return top


def main():
    cid, sec = keys()
    only = {a for a in sys.argv[1:] if not a.startswith("--")}
    old = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {"categories": []}
    prev = {c["id"]: c for c in old.get("categories", [])}
    out = []
    for cat in CATS:
        meta = {**{k: v for k, v in cat.items() if k not in ("q", "key")}, "guide": [{"q": q, "a": a} for q, a in GUIDE.get(cat["id"], [])]}
        if (("--meta" in sys.argv) or (only and cat["id"] not in only)) and cat["id"] in prev:  # --meta: 문구만 갱신
            out.append({**meta, "products": prev[cat["id"]]["products"]})
            continue
        out.append({**meta, "products": build(cat, cid, sec)})
        save(out)
    save(out)
    print("saved", OUT)


def save(cats):
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"updated": datetime.date.today().isoformat(),
                   "basis": "식품안전나라 건강기능식품 품목제조신고(I0030) + 네이버 블로그·카페 후기 글 수(인기순, 추천 아님)",
                   "categories": cats}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
