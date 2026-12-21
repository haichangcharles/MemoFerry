"""Optional providers. No model is selected or contacted on import."""

from __future__ import annotations


def chat_model(provider, model, **options):
    """Return a LangChain chat model. Pin endpoint and credentials in application code."""
    if provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model=model, **options)
    if provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(model=model, **options)
    raise ValueError("Expected openai or ollama")


def embedding_model(provider, model=None, **options):
    """Construct an explicitly selected embeddings provider."""
    if provider == "openai" and model:
        from langchain_openai import OpenAIEmbeddings

        return OpenAIEmbeddings(model=model, **options)
    if provider == "ollama" and model:
        from langchain_ollama import OllamaEmbeddings

        return OllamaEmbeddings(model=model, **options)
    if provider == "local" and model is None:
        from langchain_core.embeddings import Embeddings
        from sklearn.feature_extraction.text import HashingVectorizer

        class Local(Embeddings):
            # A small, offline lexical feature baseline with no weights.
            def __init__(self):
                self.encoder = HashingVectorizer(
                    analyzer="char_wb",
                    ngram_range=(2, 4),
                    n_features=options.pop("dimensions", 512),
                    alternate_sign=False,
                    **options,
                )

            def embed_documents(self, texts):
                return self.encoder.transform(texts).toarray().tolist()

            def embed_query(self, text):
                return self.embed_documents([text])[0]

        return Local()
    raise ValueError("Select local, or openai/ollama with an explicit model")


def answer(memory, query, *, model, **options):
    """No implicit write. Only the bounded excerpt and current question go to the model."""
    messages = memory.messages(query, **options)
    response = model.invoke(messages)
    return dict(
        content=response.content,
        usage=getattr(response, "usage_metadata", None),
        trace=memory.explain(),
    )
