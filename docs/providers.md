# Model and agent integrations

Install only the extras a deployment uses. Base storage and plans do not need any model or credential.

```bash
python -m pip install '.[local,langchain,langgraph]'
# Optional model clients
python -m pip install '.[ollama,openai]'
```

```python
from cma import Memory
from cma.providers import embedding_model
from cma.langchain import CMARetriever, memory_node

embeddings = embedding_model("local", dimensions=512)
with Memory(":memory:", embeddings=embeddings) as m:
    m.add("poster black", user_id="alice")
    print(CMARetriever(m, user_id="alice").invoke("poster"))
    recall = memory_node(m, user_id="alice")
    print(recall({"query": "poster"}))
```

The local backend uses scikit-learn HashingVectorizer for character features. It needs no model files and has limited semantic matching. The LangGraph node accepts query and returns context. Bind user and thread when constructing the node. Use a separate graph checkpointer for execution state. LangChain and LangGraph integrations use the same Memory instance.

For a configured model, pass a trusted provider and explicit model name to cma.providers.chat_model or embedding_model. Providers openai and ollama reuse the corresponding LangChain packages. Use answer(m, query, model=client, user_id=...) to send a bounded excerpt and query and return content, provider usage when supplied, and a local trace. It does not write the reply. Set the endpoint and credentials in the application. Never accept them from a conversation. External embedding providers receive the selected candidate text, not just the final excerpt. Optional tracing in upstream libraries can also see input. Review privacy and billing before use.

tests/test_providers.py exercises both chat and embedding clients against a loopback HTTP fixture. It does not validate responses from a hosted model.
