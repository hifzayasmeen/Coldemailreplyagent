import os

from crewai import Agent, Crew, Process, Task
from langchain_openai import ChatOpenAI

from config import settings


def _get_llm() -> ChatOpenAI:
    if not settings.openai_api_key:
        raise ValueError(
            "OPENAI_API_KEY is not set. Add it to your .env file before generating replies."
        )
    os.environ["OPENAI_API_KEY"] = settings.openai_api_key
    return ChatOpenAI(model=settings.openai_model, temperature=0.7)


def generate_cold_email_reply(
    company_name: str,
    contact_email: str,
    industry: str,
    notes: str,
    your_name: str,
    your_role: str,
    your_company: str,
    subject: str,
    incoming_email: str,
    tone: str = "professional and warm",
    extra_context: str = "",
) -> str:
    llm = _get_llm()

    email_analyst = Agent(
        role="Cold Email Analyst",
        goal="Understand incoming cold emails and identify intent, objections, and best response angle",
        backstory=(
            "You are an expert at reading B2B cold outreach emails. "
            "You quickly identify whether the sender wants a meeting, is pitching a product, "
            "or following up — and what a smart recipient should address."
        ),
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )

    reply_writer = Agent(
        role="Cold Email Reply Writer",
        goal="Write concise, high-converting email replies that move conversations forward",
        backstory=(
            "You write replies that sound human, not robotic. "
            "You keep emails under 150 words, use clear CTAs, and never sound desperate or overly salesy."
        ),
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )

    analyze_task = Task(
        description=(
            "Analyze this incoming cold email and summarize:\n"
            "1. Sender intent\n"
            "2. Key points to address\n"
            "3. Recommended reply strategy\n\n"
            f"Company: {company_name}\n"
            f"Industry: {industry or 'Unknown'}\n"
            f"Contact: {contact_email}\n"
            f"Subject: {subject}\n"
            f"Notes about company: {notes or 'None'}\n"
            f"Extra context: {extra_context or 'None'}\n\n"
            f"Incoming email:\n{incoming_email}"
        ),
        expected_output="A brief analysis with intent, key points, and reply strategy.",
        agent=email_analyst,
    )

    write_task = Task(
        description=(
            "Write a reply email to the cold outreach based on the analysis.\n\n"
            f"Reply as: {your_name or 'the recipient'} "
            f"({your_role or 'professional'}) "
            f"from {your_company or 'our company'}.\n"
            f"Tone: {tone}\n"
            f"Original subject: {subject}\n\n"
            "Rules:\n"
            "- Write ONLY the email body (no subject line unless asked)\n"
            "- Keep it under 150 words\n"
            "- Include a clear next step (call, meeting, or polite decline)\n"
            "- Do not use placeholder brackets like [Your Name]\n"
            "- Sign off with the sender's name if provided"
        ),
        expected_output="A complete email reply body ready to send.",
        agent=reply_writer,
        context=[analyze_task],
    )

    crew = Crew(
        agents=[email_analyst, reply_writer],
        tasks=[analyze_task, write_task],
        process=Process.sequential,
        verbose=False,
    )

    result = crew.kickoff()
    return str(result).strip()
