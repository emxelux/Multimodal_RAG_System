from pathlib import Path
import logging
from langchain.chat_models import init_chat_model
from langchain_core.prompts import ChatPromptTemplate

logger = logging.getLogger(__name__)



from pathlib import Path
import logging

from langchain.chat_models import init_chat_model
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

logger = logging.getLogger(__name__)


def stream_generation(
    query: str,
    doc_context: str,
    chat_history: list = None
):
    """
    Stream LLM responses using document context and conversation history.

    Document context remains the only source of factual evidence.
    Chat history helps interpret follow-up questions.
    """

    model = init_chat_model(
        model="openai/gpt-oss-120b",
        model_provider="groq"
    )

    system_prompt_template = Path(
        "prompts/system_prompt.txt"
    ).read_text()

    system_prompt = system_prompt_template.format(
        query=query,
        doc_context=doc_context
    )

    messages = [
        SystemMessage(content=system_prompt)
    ]

    # Add previous conversation messages.
    if chat_history:
        for message in chat_history:
            if isinstance(message, dict):
                role = message.get("role")
                content = message.get("content", "")
            else:
                role = message.role
                content = message.content

            if role == "user":
                messages.append(HumanMessage(content=content))

            elif role == "assistant":
                messages.append(AIMessage(content=content))

    # Add the current question last.
    messages.append(
        HumanMessage(content=query)
    )

    logger.info("Sending conversation-aware prompt to Groq")

    for chunk in model.stream(messages):

        if chunk.content:
            content = chunk.content

            if isinstance(content, list):
                content = "".join(
                    item.get("text", "")
                    if isinstance(item, dict)
                    else str(item)
                    for item in content
                )

            if content:
                yield content


def generation(
    query: str,
    doc_context: str,
    chat_history: list = None
):
    """Return the complete LLM response."""

    return "".join(
        stream_generation(
            query=query,
            doc_context=doc_context,
            chat_history=chat_history
        )
    )


# def generation(query: str, doc_context: str):
#     """Return the full LLM response as a single string."""
#     return "".join(stream_generation(query=query, doc_context=doc_context))