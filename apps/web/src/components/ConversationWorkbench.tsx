"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  Bot,
  Calendar,
  CheckCircle2,
  Clock,
  FileCheck2,
  Flag,
  IndianRupee,
  Mic,
  MicOff,
  RotateCcw,
  Send,
  ShieldCheck,
  SlidersHorizontal,
  User,
} from "lucide-react";
import { DICTIONARIES, type SupportedLocale } from "@/i18n/dictionaries";
import { apiFetch } from "@/lib/api";

interface Citation {
  passage_id: string;
  document_id: string;
  document_version: string;
  issuer: string;
  effective_date: string;
  section_heading?: string;
  excerpt: string;
  historical_period?: string | null;
}

interface AnswerCardResult {
  answer_id: string;
  route_used: string;
  service_code: string;
  topic_code: string;
  topic_label?: string;
  follow_up_focus?: string | null;
  confidence_label: "Verified source" | "More detail needed" | "Staff review needed";
  confidence_reason: string;
  next_action: string;
  conditions?: string[];
  exceptions?: string[];
  fees?: string | null;
  deadlines?: string | null;
  translation_notice?: string | null;
  historical_period_label?: string | null;
  citations: Citation[];
  manifest_version?: string | null;
}

interface RetainedContext {
  conversation_id?: string;
  locale?: string;
  jurisdiction_code: string;
  service_code: string | null;
  topic_code: string | null;
  effective_as_of: string | null;
  turn_count: number;
  carried_over_from_context?: boolean;
  follow_up_focus?: string | null;
}

interface InquiryResponse {
  mode: string;
  conversation_id?: string;
  retained_context?: RetainedContext;
  confidence_label?: string;
  reason?: string;
  next_action?: string;
  clarifying_question?: string;
  candidate_topics?: Array<{ service_code: string; topic_code: string; label: string }>;
  answers?: AnswerCardResult[];
  emergency?: {
    dispatch_disclaimer: string;
    instructions: string[];
    contacts: Array<{ label: string; number: string }>;
  };
}

interface ChatMessage {
  id: string;
  role: "user" | "agent";
  timestamp: string;
  locale: SupportedLocale;
  text?: string;
  response?: InquiryResponse;
  durationMs?: number;
  error?: string;
}

const STORAGE_KEY = "civicone_multiturn_session_v1";

export function ConversationWorkbench({
  locale,
  initialService = "",
  initialTopic = "",
}: {
  locale: SupportedLocale;
  initialService?: string;
  initialTopic?: string;
}) {
  const t = DICTIONARIES[locale];
  const scrollEndRef = useRef<HTMLDivElement | null>(null);

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [context, setContext] = useState<RetainedContext>({
    jurisdiction_code: "ALL",
    service_code: initialService || null,
    topic_code: initialTopic || null,
    effective_as_of: null,
    turn_count: 0,
  });
  const [showSettings, setShowSettings] = useState(false);
  const [inputText, setInputText] = useState("");
  const [loading, setLoading] = useState(false);
  const [recording, setRecording] = useState(false);
  const [voiceNote, setVoiceNote] = useState<string | null>(null);

  // Per-answer feedback drawer
  const [feedbackAnswerId, setFeedbackAnswerId] = useState<string | null>(null);
  const [feedbackType, setFeedbackType] = useState("incorrect_policy");
  const [feedbackSummary, setFeedbackSummary] = useState("");
  const [feedbackAck, setFeedbackAck] = useState<string | null>(null);

  // Restore multi-turn session across mid-conversation language switches (Page 3)
  useEffect(() => {
    try {
      const saved = window.sessionStorage.getItem(STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved) as { messages: ChatMessage[]; context: RetainedContext };
        if (Array.isArray(parsed.messages) && parsed.messages.length > 0) {
          setMessages(parsed.messages);
          setContext((prev) => ({
            ...prev,
            ...parsed.context,
            service_code: initialService || parsed.context.service_code,
            topic_code: initialTopic || parsed.context.topic_code,
          }));
          return;
        }
      }
    } catch {
      // ignore storage errors
    }

    // Seed initial welcome greeting from the agent
    setMessages([
      {
        id: "welcome-msg",
        role: "agent",
        locale,
        timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
        text: "Welcome to CivicOne. Ask any public question about housing, building permits, or social services — I'll keep track of our topic and jurisdiction across follow-up turns while citing verified official records.",
      },
    ]);
  }, [initialService, initialTopic, locale]);

  // Persist multi-turn thread in sessionStorage (cleared on tab close or New Chat)
  useEffect(() => {
    if (messages.length > 0) {
      try {
        window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ messages, context }));
      } catch {
        // ignore quota errors
      }
    }
    scrollEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, context, loading]);

  function resetConversation() {
    window.sessionStorage.removeItem(STORAGE_KEY);
    setContext({
      jurisdiction_code: context.jurisdiction_code || "ALL",
      service_code: null,
      topic_code: null,
      effective_as_of: null,
      turn_count: 0,
    });
    setFeedbackAnswerId(null);
    setFeedbackAck(null);
    setMessages([
      {
        id: `welcome-${Date.now()}`,
        role: "agent",
        locale,
        timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
        text: "Started a fresh CivicOne session. Previous context has been cleared. How can I help you today?",
      },
    ]);
  }

  async function sendTurn(
    customText?: string,
    overrideService?: string,
    overrideTopic?: string
  ) {
    const textToSend = (customText ?? inputText).trim();
    const svcToUse = overrideService ?? context.service_code;
    const topicToUse = overrideTopic ?? context.topic_code;

    if (!textToSend && !topicToUse) return;

    const nowLabel = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      locale,
      timestamp: nowLabel,
      text: textToSend || `Check approved guidance for ${svcToUse} / ${topicToUse}`,
    };

    const nextMessages = [...messages, userMsg];
    setMessages(nextMessages);
    setInputText("");
    setLoading(true);

    // Compact prior turns summary sent strictly to Private Intake (never enters Public Retrieval)
    const priorTurns = nextMessages
      .filter((m) => m.id !== "welcome-msg")
      .slice(-10)
      .map((m) => ({
        role: m.role,
        locale: m.locale,
        text: m.text?.slice(0, 300) || "",
      }));

    const resp = await apiFetch<InquiryResponse>("/api/v1/public/inquire", {
      method: "POST",
      body: JSON.stringify({
        message: textToSend,
        locale,
        jurisdiction_code: (context.jurisdiction_code || "ALL").trim().toUpperCase(),
        service_code: overrideService || null,
        topic_code: overrideTopic || null,
        effective_as_of: context.effective_as_of || null,
        conversation_id: context.conversation_id || null,
        prior_turns: priorTurns,
        retained_context: context,
      }),
    });

    setLoading(false);
    const replyTime = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

    if (!resp.ok || !resp.data) {
      setMessages((prev) => [
        ...prev,
        {
          id: `a-err-${Date.now()}`,
          role: "agent",
          locale,
          timestamp: replyTime,
          durationMs: resp.durationMs,
          error: resp.error || "Unable to verify official records right now. Please try again or speak to staff.",
        },
      ]);
      return;
    }

    if (resp.data.retained_context) {
      setContext(resp.data.retained_context);
    }

    setMessages((prev) => [
      ...prev,
      {
        id: `a-${Date.now()}`,
        role: "agent",
        locale,
        timestamp: replyTime,
        durationMs: resp.durationMs,
        response: resp.data,
      },
    ]);
  }

  async function handleSubmitFeedback(e: React.FormEvent) {
    e.preventDefault();
    if (!feedbackSummary.trim()) return;
    const resp = await apiFetch<{ report_id: string; acknowledgement: string }>("/api/v1/public/feedback", {
      method: "POST",
      body: JSON.stringify({
        answer_id: feedbackAnswerId,
        report_type: feedbackType,
        service_code: context.service_code || null,
        language: locale,
        summary: feedbackSummary,
      }),
    });
    if (resp.ok && resp.data) {
      setFeedbackAck(`${resp.data.acknowledgement} (Ref: ${resp.data.report_id})`);
      setFeedbackSummary("");
      setFeedbackAnswerId(null);
    }
  }

  function badgeClass(label?: string) {
    if (label === "Verified source") return "badge badge-verified";
    if (label === "More detail needed") return "badge badge-detail";
    return "badge badge-staff";
  }

  const starterPrompts = [
    "What are the building permit fees?",
    "Housing assistance eligibility rules",
    "What are the deadlines and exceptions?",
    "Check my application status",
  ];

  return (
    <div className="animate-in">
      <div className="chat-shell" role="region" aria-label="CivicOne multi-turn chat assistant">
        {/* Agent Top Bar */}
        <div className="chat-topbar">
          <div className="chat-agent-identity">
            <span className="chat-avatar" aria-hidden="true">
              <Bot size={22} />
            </span>
            <div>
              <strong style={{ display: "flex", alignItems: "center", gap: "0.45rem", fontSize: "1rem" }}>
                CivicOne Policy Agent
                <span className="live-dot" aria-hidden="true" />
              </strong>
              <small style={{ color: "var(--slate-500)" }}>
                Multi-turn context retained privately · Zero-PII public lookup · Signed citations only
              </small>
            </div>
          </div>

          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn btn-secondary"
              style={{ minHeight: "38px", padding: "0.35rem 0.75rem", fontSize: "0.84rem" }}
              aria-expanded={showSettings}
              onClick={() => setShowSettings((s) => !s)}
            >
              <SlidersHorizontal size={15} aria-hidden="true" />
              Context Settings
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              style={{ minHeight: "38px", padding: "0.35rem 0.75rem", fontSize: "0.84rem" }}
              onClick={resetConversation}
            >
              <RotateCcw size={15} aria-hidden="true" />
              New Chat
            </button>
          </div>
        </div>

        {/* Active Retained-Context Strip */}
        <div className="chat-context-bar" aria-label="Retained conversation context">
          <strong style={{ color: "var(--slate-500)" }}>Active Context:</strong>
          <span className="badge badge-info">Jurisdiction: {context.jurisdiction_code}</span>
          {context.service_code && <span className="badge badge-info">Service: {context.service_code}</span>}
          {context.topic_code && <span className="badge badge-verified">Topic: {context.topic_code}</span>}
          {context.effective_as_of && <span className="badge badge-detail">As of: {context.effective_as_of}</span>}
          <span className="badge badge-info">Turns: {context.turn_count}</span>
        </div>

        {/* Collapsible Context Settings Panel */}
        {showSettings && (
          <div style={{ padding: "1rem 1.25rem", background: "var(--surface-elevated)", borderBottom: "1px solid var(--slate-200)" }}>
            <div className="grid-4">
              <div className="field" style={{ marginBottom: 0 }}>
                <label htmlFor="ctx-jurisdiction">{t.jurisdictionLabel}</label>
                <input
                  id="ctx-jurisdiction"
                  value={context.jurisdiction_code}
                  onChange={(e) =>
                    setContext((c) => ({ ...c, jurisdiction_code: e.target.value.toUpperCase() || "ALL" }))
                  }
                  placeholder="ALL, WARD_01"
                />
              </div>
              <div className="field" style={{ marginBottom: 0 }}>
                <label htmlFor="ctx-service">{t.serviceLabel}</label>
                <input
                  id="ctx-service"
                  value={context.service_code || ""}
                  onChange={(e) =>
                    setContext((c) => ({ ...c, service_code: e.target.value.toUpperCase() || null }))
                  }
                  placeholder="HOUSING, PERMITS"
                />
              </div>
              <div className="field" style={{ marginBottom: 0 }}>
                <label htmlFor="ctx-topic">{t.topicLabel}</label>
                <input
                  id="ctx-topic"
                  value={context.topic_code || ""}
                  onChange={(e) =>
                    setContext((c) => ({ ...c, topic_code: e.target.value.toUpperCase() || null }))
                  }
                  placeholder="BUILDING_FEE"
                />
              </div>
              <div className="field" style={{ marginBottom: 0 }}>
                <label htmlFor="ctx-date">
                  <Calendar size={14} aria-hidden="true" /> Historical Date
                </label>
                <input
                  id="ctx-date"
                  type="date"
                  value={context.effective_as_of || ""}
                  onChange={(e) => setContext((c) => ({ ...c, effective_as_of: e.target.value || null }))}
                />
              </div>
            </div>
          </div>
        )}

        {/* Scrollable Multi-Turn Conversation Thread */}
        <div className="chat-messages" aria-live="polite">
          {messages.map((msg) => (
            <div key={msg.id} className={`chat-row ${msg.role}`}>
              {msg.role === "agent" && (
                <span className="chat-avatar" style={{ width: "34px", height: "34px" }} aria-hidden="true">
                  <Bot size={18} />
                </span>
              )}

              <div className={`chat-bubble ${msg.role}`}>
                {/* Plain text greeting or user message */}
                {msg.text && <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{msg.text}</p>}

                {/* Starter suggestion chips on the welcome message */}
                {msg.id.startsWith("welcome") && (
                  <div className="chat-quick-chips">
                    {starterPrompts.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        className="chat-chip"
                        onClick={() => void sendTurn(prompt)}
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                )}

                {/* Error bubble */}
                {msg.error && (
                  <div style={{ display: "flex", alignItems: "center", gap: "0.45rem", color: "var(--red-700)" }}>
                    <AlertCircle size={17} aria-hidden="true" />
                    <span>{msg.error}</span>
                  </div>
                )}

                {/* Structured Agent Responses */}
                {msg.response && (
                  <div>
                    {msg.response.retained_context?.carried_over_from_context && (
                      <div style={{ fontSize: "0.78rem", color: "var(--teal-700)", fontWeight: 700, marginBottom: "0.45rem" }}>
                        ↳ Retained topic from earlier turn ({msg.response.retained_context.service_code} / {msg.response.retained_context.topic_code})
                        {msg.response.retained_context.follow_up_focus
                          ? ` · Focus: ${msg.response.retained_context.follow_up_focus}`
                          : ""}
                      </div>
                    )}

                    {/* Clarification Mode */}
                    {msg.response.mode === "clarification_needed" && (
                      <div>
                        <span className={badgeClass(msg.response.confidence_label)}>
                          {msg.response.confidence_label}
                        </span>
                        <p style={{ margin: "0.5rem 0" }}>{msg.response.clarifying_question}</p>
                        <div className="chat-quick-chips">
                          {(msg.response.candidate_topics || []).map((cand) => (
                            <button
                              key={`${cand.service_code}:${cand.topic_code}`}
                              type="button"
                              className="chat-chip"
                              onClick={() =>
                                void sendTurn(`Select topic: ${cand.label}`, cand.service_code, cand.topic_code)
                              }
                            >
                              {cand.label} ({cand.service_code})
                            </button>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* Urgent Emergency Mode */}
                    {msg.response.mode === "urgent_emergency" && msg.response.emergency && (
                      <div className="emergency-banner" style={{ margin: 0 }}>
                        <h3 style={{ marginTop: 0 }}>Urgent Official Contacts</h3>
                        <p><strong>{msg.response.emergency.dispatch_disclaimer}</strong></p>
                        <ul style={{ marginBottom: 0 }}>
                          {msg.response.emergency.instructions.map((line, i) => (
                            <li key={i}>{line}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {/* Private Transition / Assisted Workflow Mode */}
                    {(msg.response.mode === "private_transition_recommended" ||
                      msg.response.mode === "assisted_workflow") && (
                      <div>
                        <span className={badgeClass(msg.response.confidence_label)}>
                          {msg.response.confidence_label}
                        </span>
                        <p style={{ margin: "0.55rem 0 0.35rem", fontWeight: 600 }}>{msg.response.next_action}</p>
                        <p style={{ margin: "0 0 0.75rem", fontSize: "0.9rem", color: "var(--slate-700)" }}>
                          {msg.response.reason}
                        </p>
                        <a href={`/${locale}/private`} className="btn btn-primary" style={{ minHeight: "38px", fontSize: "0.86rem" }}>
                          {t.privateTransitionTitle}
                          <ArrowRight size={15} aria-hidden="true" />
                        </a>
                      </div>
                    )}

                    {/* Verified Public Answers */}
                    {msg.response.mode === "public_answers" &&
                      (msg.response.answers || []).map((ans) => (
                        <div key={ans.answer_id} style={{ marginTop: "0.25rem" }}>
                          <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.4rem", marginBottom: "0.45rem" }}>
                            <span className={badgeClass(ans.confidence_label)}>
                              <CheckCircle2 size={13} aria-hidden="true" />
                              {ans.confidence_label}
                            </span>
                            <small style={{ color: "var(--slate-500)" }}>
                              {ans.route_used} · {ans.manifest_version || "unreleased"}
                            </small>
                          </div>

                          {ans.historical_period_label && <div className="alert-warning">{ans.historical_period_label}</div>}
                          {ans.translation_notice && <div className="alert-warning">{ans.translation_notice}</div>}

                          <p style={{ margin: "0.45rem 0", fontWeight: 600 }}>{ans.next_action}</p>
                          <p style={{ margin: "0 0 0.65rem", fontSize: "0.86rem", color: "var(--slate-500)" }}>
                            {ans.confidence_reason}
                          </p>

                          {(ans.fees || ans.deadlines || (ans.exceptions && ans.exceptions.length > 0)) && (
                            <div className="grid-2" style={{ gap: "0.65rem", marginBottom: "0.75rem", fontSize: "0.9rem" }}>
                              {ans.fees && (
                                <div className="citation-box" style={{ marginTop: 0 }}>
                                  <strong style={{ display: "inline-flex", alignItems: "center", gap: "0.3rem" }}>
                                    <IndianRupee size={14} aria-hidden="true" /> {t.feesHeading}:
                                  </strong>{" "}
                                  {ans.fees}
                                </div>
                              )}
                              {ans.deadlines && (
                                <div className="citation-box" style={{ marginTop: 0 }}>
                                  <strong style={{ display: "inline-flex", alignItems: "center", gap: "0.3rem" }}>
                                    <Calendar size={14} aria-hidden="true" /> {t.deadlinesHeading}:
                                  </strong>{" "}
                                  {ans.deadlines}
                                </div>
                              )}
                            </div>
                          )}

                          {ans.citations.length > 0 && (
                            <details className="gov-faq" style={{ marginBottom: "0.6rem" }}>
                              <summary style={{ fontSize: "0.86rem" }}>
                                <span style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
                                  <FileCheck2 size={15} color="var(--teal-700)" aria-hidden="true" />
                                  {t.sourcesHeading} ({ans.citations.length})
                                </span>
                                <small style={{ color: "var(--slate-500)" }}>Inspect citations</small>
                              </summary>
                              {ans.citations.map((cit) => (
                                <div key={cit.passage_id} className="citation-box">
                                  <strong>{cit.section_heading || cit.document_id}</strong>{" "}
                                  <span className="badge badge-info">
                                    {cit.document_id} v{cit.document_version}
                                  </span>
                                  <div style={{ fontSize: "0.78rem", color: "var(--slate-500)", marginTop: "0.2rem" }}>
                                    Issuer: {cit.issuer} · Effective: {cit.effective_date}
                                  </div>
                                  <p style={{ margin: "0.4rem 0 0", fontSize: "0.88rem" }}>{cit.excerpt}</p>
                                </div>
                              ))}
                            </details>
                          )}

                          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", marginTop: "0.5rem" }}>
                            <button
                              type="button"
                              className="chat-chip"
                              onClick={() => void sendTurn("What are the fees and deadlines for this?")}
                            >
                              Ask about fees &amp; dates
                            </button>
                            <button
                              type="button"
                              className="chat-chip"
                              onClick={() => setFeedbackAnswerId(ans.answer_id)}
                            >
                              <Flag size={12} style={{ marginRight: "0.25rem" }} aria-hidden="true" />
                              Report error
                            </button>
                            <a
                              href={`/${locale}/private?service=${ans.service_code}&topic=${ans.topic_code}`}
                              className="chat-chip"
                              style={{ textDecoration: "none" }}
                            >
                              Continue privately →
                            </a>
                          </div>
                        </div>
                      ))}
                  </div>
                )}

                {/* Timestamp & latency footer inside bubble */}
                <div
                  style={{
                    marginTop: "0.5rem",
                    fontSize: "0.74rem",
                    opacity: 0.78,
                    display: "flex",
                    justifyContent: "space-between",
                    gap: "0.75rem",
                  }}
                >
                  <span>{msg.timestamp}</span>
                  {msg.durationMs !== undefined && (
                    <span style={{ display: "inline-flex", alignItems: "center", gap: "0.2rem" }}>
                      <Clock size={11} aria-hidden="true" /> {msg.durationMs} ms
                    </span>
                  )}
                </div>
              </div>

              {msg.role === "user" && (
                <span className="icon-circle" style={{ width: "34px", height: "34px" }} aria-hidden="true">
                  <User size={17} />
                </span>
              )}
            </div>
          ))}

          {/* Live Agent Typing & Verification Indicator */}
          {loading && (
            <div className="chat-row agent">
              <span className="chat-avatar" style={{ width: "34px", height: "34px" }} aria-hidden="true">
                <Bot size={18} />
              </span>
              <div className="chat-bubble agent" style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
                <span className="typing-dots" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </span>
                <span style={{ fontSize: "0.88rem", color: "var(--slate-500)" }}>
                  Verifying closed-vocabulary topic &amp; signed policy records...
                </span>
              </div>
            </div>
          )}

          <div ref={scrollEndRef} />
        </div>

        {voiceNote && (
          <div style={{ padding: "0.55rem 1.25rem", background: "var(--amber-100)", fontSize: "0.84rem" }} role="status">
            <ShieldCheck size={14} style={{ verticalAlign: "middle", marginRight: "0.35rem" }} aria-hidden="true" />
            {recording ? "● Recording status active — " : ""}
            {voiceNote}
          </div>
        )}

        {/* Sticky Bottom Chat Composer */}
        <form
          className="chat-composer"
          onSubmit={(e) => {
            e.preventDefault();
            void sendTurn();
          }}
        >
          <button
            type="button"
            className="btn btn-secondary"
            style={{ minWidth: "44px", padding: "0 0.75rem" }}
            aria-label={recording ? t.voiceRecordStop : t.voiceRecordStart}
            aria-pressed={recording}
            onClick={() => {
              setRecording((r) => !r);
              setVoiceNote(t.voiceUnavailable);
            }}
          >
            {recording ? <MicOff size={18} aria-hidden="true" /> : <Mic size={18} aria-hidden="true" />}
          </button>

          <label htmlFor="chat-composer-input" className="skip-link">
            {t.questionLabel}
          </label>
          <textarea
            id="chat-composer-input"
            rows={1}
            value={inputText}
            onChange={(e) => setInputText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void sendTurn();
              }
            }}
            placeholder="Message CivicOne... (Press Enter to send, Shift+Enter for new line)"
          />

          <button type="submit" className="btn btn-primary" disabled={loading || !inputText.trim()}>
            <Send size={17} aria-hidden="true" />
            Send
          </button>
        </form>
      </div>

      {/* Inline Feedback Modal/Card */}
      {feedbackAnswerId && (
        <form className="card animate-in" style={{ marginTop: "1.25rem" }} onSubmit={handleSubmitFeedback}>
          <h3 style={{ marginTop: 0 }}>{t.feedbackHeading}</h3>
          <div className="field">
            <label htmlFor="feedback-type">Report category</label>
            <select id="feedback-type" value={feedbackType} onChange={(e) => setFeedbackType(e.target.value)}>
              <option value="incorrect_policy">Incorrect policy / outdated rule (Knowledge Owner)</option>
              <option value="translation_dispute">Translation dispute (Bilingual Knowledge Owner)</option>
              <option value="service_complaint">Service complaint (Supervisor)</option>
              <option value="harm_report">Potential harm report (4-hour urgent SLA)</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="feedback-summary">Describe what is incorrect or needs review</label>
            <textarea
              id="feedback-summary"
              rows={3}
              value={feedbackSummary}
              onChange={(e) => setFeedbackSummary(e.target.value)}
              required
            />
          </div>
          <div style={{ display: "flex", gap: "0.6rem" }}>
            <button type="submit" className="btn btn-primary">
              {t.feedbackSubmit}
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => setFeedbackAnswerId(null)}>
              Cancel
            </button>
          </div>
        </form>
      )}

      {feedbackAck && (
        <div className="card animate-in" style={{ marginTop: "1rem" }} role="status">
          <strong>{feedbackAck}</strong>
        </div>
      )}
    </div>
  );
}
