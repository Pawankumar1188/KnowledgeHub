
import requests
import streamlit as st


API_URL = "http://127.0.0.1:8000"
MAX_FILE_SIZE = 10 * 1024 * 1024

st.set_page_config(
    page_title="Enterprise Knowledge Assistant",
    page_icon="📚",
    layout="centered"
)

if "messages" not in st.session_state:
    st.session_state.messages = []


def clear_authentication(notice=None):
    for key in ("access_token", "auth_user", "documents", "flash_message"):
        st.session_state.pop(key, None)
    st.session_state.messages = []
    st.session_state["_clear_protected_widget_state"] = True
    if notice:
        st.session_state["auth_notice"] = notice


def authorized_request(method, url, **kwargs):
    headers = dict(kwargs.pop("headers", {}) or {})
    headers["Authorization"] = f"Bearer {st.session_state['access_token']}"
    response = requests.request(method, url, headers=headers, **kwargs)
    if response.status_code == 401:
        clear_authentication("Your session expired or is no longer valid. Please log in again.")
        st.rerun()
    return response


if not st.session_state.get("access_token") and st.session_state.pop("_clear_protected_widget_state", False):
    for key in list(st.session_state):
        if key in {"login_password", "document_upload", "chat_input"} or key.startswith("confirm_"):
            st.session_state.pop(key, None)


if not st.session_state.get("access_token"):
    st.title("Enterprise Knowledge Assistant")
    st.caption("Sign in to access the knowledge assistant.")
    if st.session_state.get("auth_notice"):
        st.warning(st.session_state.pop("auth_notice"))
    with st.form("login_form"):
        login_username = st.text_input("Username", max_chars=64)
        login_password = st.text_input("Password", type="password", max_chars=1024, key="login_password")
        login_submitted = st.form_submit_button("Login", type="primary")
    if login_submitted:
        try:
            response = requests.post(f"{API_URL}/auth/login", json={
                "username": login_username, "password": login_password
            }, timeout=15)
            if response.status_code == 401:
                st.error("Invalid username or password.")
            elif response.status_code == 422:
                st.error("Enter a valid username and password.")
            else:
                response.raise_for_status()
                result = response.json()
                st.session_state["access_token"] = result["access_token"]
                st.session_state["messages"] = []
                st.session_state.pop("auth_notice", None)
                st.rerun()
        except requests.RequestException as error:
            response = getattr(error, "response", None)
            detail = ""
            if response is not None:
                try:
                    detail = response.json().get("detail", "")
                except (ValueError, AttributeError):
                    detail = ""
            st.error(str(detail) if detail else "Login service is unavailable. Check the API and try again.")
        except (ValueError, KeyError):
            st.error("The login service returned an invalid response.")
    st.stop()

st.session_state.pop("login_password", None)

try:
    current_user_response = authorized_request("GET", f"{API_URL}/auth/me", timeout=10)
    current_user_response.raise_for_status()
    st.session_state["auth_user"] = current_user_response.json()
except requests.RequestException:
    st.error("Your account could not be verified right now. Check the API and retry.")
    st.stop()


# ----------------------------------
# API HELPERS
# ----------------------------------

def fetch_documents():
    response = authorized_request(
        "GET",
        f"{API_URL}/documents",
        timeout=30
    )
    response.raise_for_status()
    return response.json()


def delete_document(document_id):
    response = authorized_request(
        "DELETE",
        f"{API_URL}/documents/{document_id}",
        timeout=60
    )
    response.raise_for_status()
    return response.json()


# ----------------------------------
# CITATION DISPLAY
# ----------------------------------

def show_sources(sources, citations_used, evidence_chunk_ids=None):

    evidence_chunk_ids = evidence_chunk_ids or set()

    def location(source):
        locator = source.get("source_locator")
        if locator:
            return locator
        if source.get("page"):
            return f"Page {source['page']}"
        return "Source location unavailable"

    cited = [
        source for source in sources
        if source["label"] in citations_used
    ]

    others = [
        source for source in sources
        if source["label"] not in citations_used
    ]

    with st.expander(
        f"View sources ({len(cited)} cited)"
    ):

        if cited:
            st.markdown("**Cited sources**")

            for source in cited:
                st.write(
                    f"[{source['label']}] "
                    f"{source['filename']} "
                    f"— {location(source)}"
                )
                if source.get("chunk_id") not in evidence_chunk_ids:
                    st.caption(source["snippet"])
        else:
            st.write("No citations provided.")

        if others:
            st.divider()
            st.markdown("**Other retrieved context**")

            for source in others:
                st.write(
                    f"[{source['label']}] "
                    f"{source['filename']} "
                    f"— {location(source)}"
                )
                if source.get("chunk_id") not in evidence_chunk_ids:
                    st.caption(source["snippet"])


def show_assistant_message(message):

    st.markdown(message["content"])

    status = message.get("citation_status", "")
    grounding = message.get("grounding_status", "")

    if grounding == "supported_by_verifier":
        st.success("Claims passed automated evidence checks.")
    elif grounding == "partially_supported":
        st.warning("Some claims lacked sufficient evidence and were removed.")
    elif grounding == "unsupported":
        st.info("Insufficient evidence was found in the provided documents.")
    elif grounding == "verification_failed":
        st.error("Automated evidence verification is unavailable; no unverified answer was shown.")

    unique_evidence = {}
    for detail in message.get("grounding_details", []):
        if detail.get("verdict") != "supported":
            continue
        for evidence in detail.get("evidence", []):
            key = (
                evidence.get("source_label"),
                evidence.get("filename"),
                evidence.get("source_locator"),
                evidence.get("excerpt", ""),
            )
            item = unique_evidence.setdefault(
                key,
                {"evidence_ids": set(), "chunk_id": evidence.get("chunk_id")},
            )
            if evidence.get("evidence_id"):
                item["evidence_ids"].add(evidence["evidence_id"])

    if unique_evidence:
        with st.expander(f"Verified evidence ({len(unique_evidence)})", expanded=False):
            for (source_label, filename, locator, excerpt), item in unique_evidence.items():
                evidence_ids = ", ".join(sorted(item["evidence_ids"])) or "Verified evidence"
                citation = f" [{source_label}]" if source_label else ""
                st.caption(
                    f"{evidence_ids}{citation} | {filename or 'Source'} | "
                    f"{locator or 'Location unavailable'}"
                )
                st.text(excerpt)

    if status in ["missing", "invalid"]:
        st.warning(f"Citation status: {status}")

    elif status == "format_valid_not_fact_checked":
        st.caption(
            "Citation labels checked; factual support "
            "not automatically verified."
        )

    if message.get("sources"):
        evidence_chunk_ids = {
            item["chunk_id"] for item in unique_evidence.values() if item["chunk_id"]
        }
        show_sources(
            message["sources"],
            message.get("citations_used", []),
            evidence_chunk_ids=evidence_chunk_ids,
        )

# ----------------------------------
# SIDEBAR
# ----------------------------------

with st.sidebar:

    st.title("📚 Knowledge Base")

    st.caption("Enterprise GenAI Assistant")

    authenticated_user = st.session_state["auth_user"]
    st.write(f"**Signed in:** {authenticated_user['username']} ({authenticated_user['role']})")
    if st.button("Logout", use_container_width=True):
        clear_authentication()
        st.rerun()

    try:
        health = requests.get(
            f"{API_URL}/health",
            timeout=5
        )
        health.raise_for_status()
        health_data = health.json()
        services = health_data.get("services", {})
        st.markdown("**Service availability**")
        for name, label in (("fastapi", "FastAPI"), ("chromadb", "ChromaDB"),
                            ("ollama", "Ollama embedding service"),
                            ("embedding_model_status", f"Embedding: {services.get('embedding_model', 'configured')}") ,
                            ("generation_status", f"Generation: {services.get('generation_provider', 'configured')} / {services.get('generation_model', '')}")):
            available = services.get(name) == "available"
            (st.success if available else st.error)(f"{label}: {'available' if available else 'unavailable'}")

    except requests.RequestException:
        st.error("FastAPI disconnected")

    if "flash_message" in st.session_state:
        st.success(st.session_state.pop("flash_message"))

    st.divider()

    is_admin = authenticated_user["role"] == "admin"

    if is_admin:
        # DOCUMENT UPLOAD
        st.subheader("Upload Document")

        uploaded_file = st.file_uploader(
            "Choose a document (PDF, CSV, JSON, XLSX, DOCX, TXT; max 10 MB)",
            type=["pdf", "csv", "json", "xlsx", "docx", "txt"],
            accept_multiple_files=False,
            key="document_upload"
        )

        if uploaded_file is not None:

            st.caption(f"Selected: {uploaded_file.name}")

            if st.button(
                "Upload and Index",
                type="primary",
                use_container_width=True
            ):

                if uploaded_file.size > MAX_FILE_SIZE:
                    st.error("File must be 10 MB or smaller.")

                else:
                    with st.spinner("Processing document..."):

                        try:
                            response = authorized_request(
                                "POST",
                                f"{API_URL}/documents/upload",
                                files={
                                    "file": (
                                        uploaded_file.name,
                                        uploaded_file.getvalue(),
                                        {"pdf":"application/pdf", "csv":"text/csv", "json":"application/json", "xlsx":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document", "txt":"text/plain"}.get(uploaded_file.name.rsplit('.',1)[-1].lower(), "application/octet-stream")
                                    )
                                },
                                timeout=300
                            )

                            response.raise_for_status()
                            result = response.json()

                            st.success("Document indexed!")

                            st.write(f"Records/pages/paragraphs: {result.get('records', 0)}")
                            st.write(f"Chunks: {result['chunks_created']}")
                            st.write(f"Indexed: {result['indexed_chunks']}")

                        except requests.RequestException as error:
                            detail = ""
                            if getattr(error, "response", None) is not None:
                                try:
                                    detail = error.response.json().get("detail", "")
                                except ValueError:
                                    detail = ""
                            if isinstance(detail, dict) and detail.get("message") == "Duplicate document content":
                                st.warning(f"This content is already indexed (document ID: {detail.get('document_id')}).")
                            elif error.response is not None and error.response.status_code == 403:
                                st.error("Administrator permission is required to upload documents.")
                            else:
                                st.error(f"Upload failed: {detail or 'The service could not process this file.'}")

                        except (ValueError, KeyError):
                            st.error("Invalid backend response.")
    else:
        st.info("Document upload and deletion are available to admins only.")

    st.divider()

    # DOCUMENT MANAGEMENT
    st.subheader("Manage Documents")

    try:
        result = fetch_documents()

        documents = result.get("documents", [])

        st.metric(
            "Total Documents",
            result.get("total_documents", 0)
        )

        if not documents:
            st.info("No documents uploaded yet.")

        for document in documents:

            document_id = document["document_id"]
            filename = document["filename"]

            with st.expander(filename):

                st.caption(
                    f"ID: {document_id[:12]}..."
                )

                st.write(
                    f"Chunks: {document['chunks_created']}"
                )
                st.write(f"File type: {document.get('file_type', 'pdf')}")

                st.write(
                    f"Indexed: {document['indexed_chunks']}"
                )

                if is_admin:
                    confirm = st.checkbox(
                        "I want to permanently delete this document",
                    key=f"confirm_{document_id}"
                    )

                    if st.button(
                        "Delete Document",
                        key=f"delete_{document_id}",
                        disabled=not confirm,
                        use_container_width=True
                    ):

                        with st.spinner("Deleting document..."):

                            try:
                                deletion = delete_document(document_id)

                                st.session_state["flash_message"] = (
                                    f"Deleted {filename}. Vectors removed: {deletion['vectors_deleted']}"
                                )

                                st.rerun()

                            except requests.RequestException as error:
                                response = error.response
                                if response is not None and response.status_code == 403:
                                    st.error("Administrator permission is required to delete documents.")
                                else:
                                    request_id = response.headers.get("X-Request-ID") if response is not None else None
                                    st.error("Deletion failed. The service could not complete the request.")
                                    if request_id:
                                        st.caption(f"Request ID: {request_id}")

    except requests.RequestException as error:
        st.error("Could not load documents. Check service availability and retry.")

    st.divider()

    st.write("**LLM:** Llama 3.2 (3B)")
    st.write("**Vector DB:** ChromaDB")
    st.write("**Embedding:** MiniLM-L6-v2")

    st.divider()

    if st.button(
        "Clear Conversation",
        use_container_width=True
    ):
        st.session_state.messages = []
        st.rerun()

    st.caption(
        "Local prototype. Multi-tenant isolation is not enabled."
    )


# ----------------------------------
# CHAT INTERFACE
# ----------------------------------

st.title("Enterprise Knowledge Assistant")

st.caption(
    "Ask anything about your uploaded documents."
)


# Display previous chat messages
for message in st.session_state.messages:

    with st.chat_message(message["role"]):

        if message["role"] == "assistant":
            show_assistant_message(message)
        else:
            st.markdown(message["content"])


question = st.chat_input(
    "Ask anything about your uploaded documents...", key="chat_input"
)

if question and question.strip():

    question = question.strip()

    st.session_state.messages.append({
        "role": "user",
        "content": question
    })

    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):

        with st.spinner("Searching knowledge base..."):

            try:
                response = authorized_request(
                    "POST",
                    f"{API_URL}/chat/ask",
                    json={"question": question},
                    timeout=200
                )

                response.raise_for_status()
                data = response.json()

                assistant_message = {
                    "role": "assistant",
                    "content": data["answer"],
                    "sources": data.get(
                        "retrieved_sources", []
                    ),
                    "citations_used": data.get(
                        "citations_used", []
                    ),
                    "citation_status": data.get(
                        "citation_status", ""
                    ),
                    "grounding_status": data.get("grounding_status", ""),
                    "grounding_details": data.get("grounding_details", [])
                }

            except requests.RequestException as error:
                response = getattr(error, "response", None)
                status_code = response.status_code if response is not None else None
                request_id = response.headers.get("X-Request-ID") if response is not None else None
                detail = ""
                if response is not None:
                    try:
                        detail = response.json().get("detail", "")
                    except (ValueError, AttributeError):
                        detail = ""
                if status_code == 403:
                    user_message = "Your account does not have permission to perform this action."
                elif status_code in (400, 422):
                    user_message = str(detail) or "Question rejected by input validation."
                elif status_code == 503:
                    user_message = str(detail) or "Knowledge assistant is temporarily unavailable. Please try again."
                elif response is None:
                    user_message = "Unable to contact the RAG backend. Check service availability and retry."
                else:
                    user_message = "The request could not be completed. Please try again."
                assistant_message = {
                    "role": "assistant",
                    "content": user_message,
                    "sources": [],
                    "citations_used": [],
                    "citation_status": "",
                    "grounding_status": ""
                }

                st.error(user_message)
                if request_id:
                    st.caption(f"Request ID: {request_id}")

            except (ValueError, KeyError):

                assistant_message = {
                    "role": "assistant",
                    "content": "Invalid response from backend.",
                    "sources": [],
                    "citations_used": [],
                    "citation_status": "",
                    "grounding_status": ""
                }

        show_assistant_message(assistant_message)

        st.session_state.messages.append(
            assistant_message
        )
