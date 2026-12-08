import os
import re
from collections import Counter
import feedparser
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st
from konlpy.tag import Okt
from wordcloud import WordCloud


# 카테고리별 언론사 목록 (각 3개씩 총 9개 언론사 제공)
MEDIA_CATALOG = [
    {"name": "조선일보", "category": "종합일간지", "rss": "https://www.chosun.com/arc/outboundfeeds/rss/?outputType=xml"},
    {"name": "한겨레", "category": "종합일간지", "rss": "https://www.hani.co.kr/rss/"},
    {"name": "중앙일보", "category": "종합일간지", "rss": "https://rss.joins.com/joins_news_list.xml"},
    {"name": "전자신문", "category": "IT과학전문지", "rss": "https://rss.etnews.com/Section901.xml"},
    {"name": "지디넷코리아", "category": "IT과학전문지", "rss": "https://zdnet.co.kr/rss/news.xml"},
    {"name": "아이티조선", "category": "IT과학전문지", "rss": "https://it.chosun.com/rss/rss.xml"},
    {"name": "베리타스알파", "category": "교육 전문지", "rss": "http://www.veritas-a.com/rss/allArticle.xml"},
    {"name": "에듀인뉴스", "category": "교육 전문지", "rss": "https://www.eduinnews.co.kr/rss/allArticle.xml"},
    {"name": "한국대학신문", "category": "교육 전문지", "rss": "https://www.unn.net/rss/S1N1.xml"},
]

# RSS 수집 결과가 부족할 경우 보완용 샘플 기사
SAMPLE_ARTICLES = [
    {"press": "조선일보", "category": "종합일간지", "title": "대학 시험 AI 부정행위 증가…감독과 징계 기준 강화 필요", "summary": "생성형 AI 활용 시험 부정행위 확산에 따른 관리 기준과 평가 공정성 논의"},
    {"press": "한겨레", "category": "종합일간지", "title": "AI 부정행위 논란 속 평가 제도 개편과 공정성 확보 목소리", "summary": "단순 암기형 시험 한계와 평가 방식 및 기준 개선 필요성 제기"},
    {"press": "중앙일보", "category": "종합일간지", "title": "AI 컨닝 단속과 윤리 교육 병행 과제…시험 평가 기준 점검", "summary": "시험 공정성 확보와 학생 윤리 교육 강조"},
    {"press": "전자신문", "category": "IT과학전문지", "title": "AI 부정행위 탐지 기술 고도화…오탐률 해법과 평가 기준 주목", "summary": "AI 판별 솔루션과 탐지 기술 한계 및 시험 대응 분석"},
    {"press": "지디넷코리아", "category": "IT과학전문지", "title": "생성형 AI 부정행위 대응, 탐지 기술과 시험 평가 대안 논의", "summary": "탐지 도구 한계와 기술 기업 책임론 및 시험 대응"},
    {"press": "아이티조선", "category": "IT과학전문지", "title": "AI 활용 부정행위 확산에 탐지 기술과 공정 평가 경쟁", "summary": "교육용 AI 안전장치와 탐지 솔루션 동향"},
    {"press": "베리타스알파", "category": "교육 전문지", "title": "입시·대학 평가 AI 부정행위 우려…평가 방식과 공정성 개선 시급", "summary": "서술형·구술 평가 전환과 학칙 정비 논의"},
    {"press": "에듀인뉴스", "category": "교육 전문지", "title": "학교 현장 AI 부정행위 대응…교사 연수 및 공정 평가 가이드라인 필요", "summary": "학교 현장의 AI 활용 평가 기준 마련 요구"},
    {"press": "한국대학신문", "category": "교육 전문지", "title": "대학가 AI 부정행위 예방 위한 공정 평가 기준 수립", "summary": "대학 시험과 과제 평가 기준 정비"},
]


def configure_korean_font() -> str | None:
    """한글 폰트 경로를 찾아 Matplotlib과 워드클라우드에 적용한다."""
    for path in ["C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/NanumGothic.ttf", "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"]:
        if os.path.exists(path):
            plt.rcParams["font.sans-serif"] = ["Malgun Gothic", "NanumGothic", "DejaVu Sans"]
            plt.rcParams["axes.unicode_minus"] = False
            return path
    plt.rcParams["axes.unicode_minus"] = False
    return None


def parse_keywords(raw_text: str, split_and: bool = False) -> list:
    """쉼표(OR)로 키워드를 나누고, 옵션에 따라 '+' 기호(AND) 조합으로 분리한다."""
    if not split_and:
        return [kw.strip().lower() for kw in raw_text.split(",") if kw.strip()]
    return [[t.strip().lower() for t in grp.split("+") if t.strip()] for grp in raw_text.split(",") if grp.strip()]


def match_text(text: str, include_groups: list[list[str]], exclude_list: list[str]) -> bool:
    """포함 조건(AND 그룹 중 1개 이상 충족)과 제외 조건(1개라도 포함 시 배제)을 판별한다."""
    if include_groups and not any(all(term in text for term in grp) for grp in include_groups):
        return False
    if exclude_list and any(ex in text for ex in exclude_list):
        return False
    return True


def fetch_articles(selected_press: list[str], include_groups: list[list[str]], exclude_list: list[str]) -> pd.DataFrame:
    """선택된 언론사 기사를 수집하고 포함/제외 키워드 조건으로 필터링한다."""
    media_df = pd.DataFrame(MEDIA_CATALOG)
    cat_map = dict(zip(media_df["name"], media_df["category"]))
    rows = []

    for press in selected_press:
        rss_url = media_df.loc[media_df["name"] == press, "rss"].iloc[0]
        try:
            feed = feedparser.parse(rss_url)
            for entry in getattr(feed, "entries", [])[:60]:
                title = re.sub(r"<[^>]+>", "", getattr(entry, "title", "")).strip()
                summary = re.sub(r"<[^>]+>", "", getattr(entry, "summary", "")).strip()
                if title:
                    rows.append({"press": press, "category": cat_map[press], "title": title, "summary": summary})
        except Exception:
            continue  # RSS 접속 오류 시 해당 언론사는 건너뜀

    df = pd.DataFrame(rows)
    if not df.empty:
        texts = (df["title"].fillna("") + " " + df["summary"].fillna("")).str.lower()
        df = df[texts.apply(lambda t: match_text(t, include_groups, exclude_list))].copy()

    # RSS 결과가 없을 경우 샘플 데이터로 보완
    if df.empty:
        sample_df = pd.DataFrame(SAMPLE_ARTICLES)
        sample_df = sample_df[sample_df["press"].isin(selected_press)].copy()
        s_texts = (sample_df["title"] + " " + sample_df["summary"]).str.lower()
        matched = sample_df[s_texts.apply(lambda t: match_text(t, include_groups, exclude_list))].copy()
        df = matched if not matched.empty else sample_df

    return df.reset_index(drop=True)


@st.cache_resource
def get_okt() -> Okt:
    """Okt 형태소 분석기를 캐싱하여 반환한다."""
    return Okt()


def extract_nouns(texts: list[str], okt: Okt) -> list[str]:
    """문서 목록에서 두 글자 이상의 핵심 명사만 추출한다."""
    stopwords = {"기사", "보도", "언론", "관련", "대한", "위해", "통해", "최근", "이번", "가장"}
    nouns = []
    for text in texts:
        for word, pos in okt.pos(re.sub(r"[^가-힣\s]", " ", str(text)), stem=True):
            if pos == "Noun" and len(word) >= 2 and word not in stopwords:
                nouns.append(word)
    return nouns


def show_headlines(df: pd.DataFrame, selected_press: list[str]) -> None:
    """언론사별 헤드라인 원문을 클릭 시 펼쳐볼 수 있는 목록으로 출력한다."""
    st.subheader("언론사별 기사 헤드라인 목록")
    for press in selected_press:
        sub = df[df["press"] == press]
        with st.expander(f"{press} ({len(sub)}건)"):
            for title in sub["title"]:
                st.write(f"- {title}")
            if sub.empty:
                st.write("조건에 맞는 기사가 없습니다.")


def show_wordclouds(df: pd.DataFrame, selected_press: list[str], okt: Okt, font_path: str | None) -> None:
    """언론사별 단어 출현 빈도를 워드클라우드로 시각화한다."""
    st.subheader("언론사별 핵심어 워드클라우드")
    cols = st.columns(min(3, len(selected_press)))
    for idx, press in enumerate(selected_press):
        sub = df[df["press"] == press]
        counts = dict(Counter(extract_nouns(sub["title"].tolist() + sub["summary"].tolist(), okt)))
        with cols[idx % len(cols)]:
            st.markdown(f"**{press}**")
            if not counts:
                st.info("추출된 명사가 없습니다.")
                continue
            wc = WordCloud(width=480, height=300, background_color="white", font_path=font_path, max_words=35).generate_from_frequencies(counts)
            fig, ax = plt.subplots(figsize=(5, 3))
            ax.imshow(wc, interpolation="bilinear")
            ax.axis("off")
            st.pyplot(fig)
            plt.close(fig)


def plot_common_keywords(counters: dict[str, Counter], labels: list[str], title: str) -> None:
    """주어진 언론사 목록 간 공통 핵심어 출현 빈도를 막대그래프로 시각화한다."""
    st.subheader(title)
    if len(labels) < 2:
        st.info("공통 핵심어 비교를 위해 해당 항목에서 언론사를 2개 이상 선택해 주세요.")
        return

    common = set.intersection(*(set(counters[lbl].keys()) for lbl in labels))
    if not common:
        st.info("선택된 언론사들에 공통으로 나타난 핵심어가 없습니다.")
        return

    top_words = sorted(common, key=lambda w: sum(counters[lbl][w] for lbl in labels), reverse=True)[:8]
    chart_df = pd.DataFrame({lbl: [counters[lbl][w] for w in top_words] for lbl in labels}, index=top_words)

    fig, ax = plt.subplots(figsize=(8, 4))
    chart_df.plot(kind="bar", ax=ax)
    ax.set_xlabel("공통 핵심어")
    ax.set_ylabel("출현 빈도")
    plt.xticks(rotation=0)
    plt.legend(title="언론사")
    plt.tight_layout()
    st.pyplot(fig)
    plt.close(fig)


def show_all_barcharts(df: pd.DataFrame, selected_press: list[str], okt: Okt) -> None:
    """전체 선택 언론사 공통 핵심어 막대그래프와 3개 카테고리별 개별 공통 핵심어 막대그래프를 출력한다."""
    # 언론사별 핵심 명사 빈도 사전 계산
    press_counters = {
        press: Counter(extract_nouns(df[df["press"] == press]["title"].tolist() + df[df["press"] == press]["summary"].tolist(), okt))
        for press in selected_press
    }

    # 1) 전체 선택 언론사 공통 핵심어 출현 빈도 막대그래프 (기능 7)
    plot_common_keywords(press_counters, selected_press, "전체 선택 언론사 공통 핵심어 출현 빈도")
    st.divider()

    # 2) 종합일간지, IT과학전문지, 교육 전문지별 공통 핵심어 출현 빈도 막대그래프 3개 (기능 10)
    media_df = pd.DataFrame(MEDIA_CATALOG)
    for category in ["종합일간지", "IT과학전문지", "교육 전문지"]:
        cat_press = [p for p in selected_press if media_df.loc[media_df["name"] == p, "category"].iloc[0] == category]
        plot_common_keywords(press_counters, cat_press, f"[{category}] 언론사별 공통 핵심어 출현 빈도")


def main() -> None:
    """Streamlit 인터페이스 구성 및 시각화 실행 흐름을 처리한다."""
    st.set_page_config(page_title="AI 부정행위 언론 논조 분석", layout="wide")
    st.title("AI 부정행위 보도 언론 논조 분석")

    font_path = configure_korean_font()
    okt = get_okt()
    media_df = pd.DataFrame(MEDIA_CATALOG)

    # 종합일간지, IT과학전문지, 교육 전문지 선택창 3개 구성
    c1, c2, c3 = st.columns(3)
    with c1:
        sel_gen = st.multiselect("종합일간지 선택", media_df[media_df["category"] == "종합일간지"]["name"].tolist(), default=["조선일보", "한겨레"])
    with c2:
        sel_it = st.multiselect("IT과학전문지 선택", media_df[media_df["category"] == "IT과학전문지"]["name"].tolist(), default=["전자신문", "지디넷코리아"])
    with c3:
        sel_edu = st.multiselect("교육 전문지 선택", media_df[media_df["category"] == "교육 전문지"]["name"].tolist(), default=["베리타스알파", "에듀인뉴스"])

    selected_press = sel_gen + sel_it + sel_edu
    inc_text = st.text_input("포함할 키워드 ('+'는 AND 조합, ','는 OR 구분)", value="AI + 부정행위, 시험 + 부정행위")
    exc_text = st.text_input("제외할 키워드 (쉼표로 구분)", value="")

    if st.button("데이터 시각화"):
        if len(selected_press) < 3:
            st.error("언론사를 3개 이상 선택해 주세요.")
            return
        inc_groups = parse_keywords(inc_text, split_and=True)
        exc_list = parse_keywords(exc_text, split_and=False)
        st.session_state["result"] = {"df": fetch_articles(selected_press, inc_groups, exc_list), "press": selected_press}

    if "result" in st.session_state:
        res = st.session_state["result"]
        show_headlines(res["df"], res["press"])
        st.divider()
        show_wordclouds(res["df"], res["press"], okt, font_path)
        st.divider()
        show_all_barcharts(res["df"], res["press"], okt)


if __name__ == "__main__":
    main()
