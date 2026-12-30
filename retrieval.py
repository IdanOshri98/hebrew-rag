from functools import lru_cache

from anthropic import Anthropic
from openai import OpenAI
from supabase import Client, create_client

from settings import get_settings


@lru_cache(maxsize=1)
def get_openai_client() -> OpenAI:
    settings = get_settings()

    return OpenAI(
        api_key=settings.openai_api_key.get_secret_value(),
    )


@lru_cache(maxsize=1)
def get_supabase_client() -> Client:
    settings = get_settings()

    return create_client(
        settings.supabase_url,
        settings.supabase_key.get_secret_value(),
    )

MATCH_FUNCTIONS = {
    300: "match_chunks_300",
    600: "match_chunks",
    900: "match_chunks_900",
}

## מציאת קטעים
## הפונקציה הופכת שאלה לוקטור ומוצאת את חמשת הקטעים בדאטה שהכי קרובים אליו
def retrieve(question, k=5, include_usage=False,  *, chunk_size=600, hybrid=False, contextual=False):
    if hybrid and chunk_size != 600:
        raise ValueError("Hybrid search is configured for 600-token chunks.")

    embedding_res = get_openai_client().embeddings.create(
        model="text-embedding-3-small",
        input=question,
        dimensions=1536
    )

    params = {
        "query_embedding": embedding_res.data[0].embedding,
        "match_count": k,
    }

    if contextual:
        match_function = "match_chunks_contextual"
    elif hybrid:
        match_function = "match_chunks_hybrid"
        params["query_text"] = question
    else:
        match_function = MATCH_FUNCTIONS[chunk_size]

    search_res = get_supabase_client().rpc(match_function, params).execute()

    if include_usage:
        return search_res.data, embedding_res.usage.total_tokens

    return search_res.data

def translate_query(question, llm):
    response = llm.messages.create(
        model="claude-haiku-4-5",
        max_tokens=256,
        system=(
            "Translate the Hebrew search question into English. "
            "Preserve names already written in Latin script, including accents. "
            "For names written in Hebrew, use their established spelling when known. "
            "Preserve the meaning of the question. "
            "Return only the translated question, without answering it."
        ),
        messages=[{"role": "user", "content": question}],
    )

    translated = "".join(
        block.text for block in response.content if block.type == "text"
    ).strip()

    if not translated or response.stop_reason == "max_tokens":
        raise ValueError("Query translation was empty or incomplete.")

    return translated, response.usage

## מכינים את מה שקלוד יקרא
## מקבלת שאלה ואת הקטעים שנשלפו ומחזירה מחרוזתת - הפרומפט. הפרומפט מכיל את ההוראות, השאלה ואת הקטעים ממוספרים.
def build_prompt(question, chunks):
    sources = []

    for number, chunk in enumerate(chunks, start=1):
        source = (
            f"[{number}] {chunk['title']} - {chunk['section']}\n"
            f"{chunk['text']}"
        )
        sources.append(source)

    context = "\n\n".join(sources)

    return f"""ענה בעברית פשוטה על השאלה, על סמך המקורות שלהלן בלבד.
                ליד כל טענה עובדתית ציין את מספר המקור שתומך בה, למשל [2].
                אם חסר מידע על אחד מחלקי השאלה, ציין מה חסר וענה רק על החלקים שהמקורות תומכים בהם.
                אם המקורות לא עונים על אף חלק מהשאלה, החזר רק את המשפט הבא, בלי כותרת, נקודה או טקסט נוסף:
                לא מצאתי מידע על זה במקורות


                שאלה:
                {question}

                מקורות:
                {context}
                """

def generate_answer(question, chunks, llm):
    res = llm.messages.create(
        model="claude-haiku-4-5",
        max_tokens=800,
        messages=[{"role": "user", "content": build_prompt(question, chunks)}],
    )

    text_parts = [
        block.text for block in res.content if block.type == "text"
    ]
    answer = "".join(text_parts).strip()

    return answer, res.usage

if __name__ == "__main__":
    settings = get_settings()

    question = "Why was the Colosseum built and what was it used for?"
    chunks = retrieve(question)
    prompt = build_prompt(question, chunks)
    claude = Anthropic(api_key=settings.anthropic_api_key.get_secret_value())

    res = claude.messages.create(
        model="claude-haiku-4-5",
        max_tokens=800,
        messages=[{"role": "user", "content": prompt}],
    )

    text_parts = []

    for block in res.content:
        if block.type == "text":
            text_parts.append(block.text)

    answer = "".join(text_parts)
    print(answer)
    print("Stop reason:", res.stop_reason)

