import React, { useEffect, useRef, useState } from 'react';
import {
  Database,
  FileText,
  Send,
  ShieldCheck,
  Lock,
  BookOpen,
} from 'lucide-react';
import {
  SUGGESTED_PROMPTS,
  matchCopilotAnswer,
  type CopilotResponsePayload,
  type CopilotRagCard,
} from '../data/copilot';
import { useApp } from '../context/AppContext';
import { queryCopilot } from '../api/client';
import { Badge, Button, Card, Modal } from '../components/ui';

interface ChatMessage {
  id: string;
  sender: 'user' | 'assistant';
  text: string;
  payload?: CopilotResponsePayload;
}

export const CopilotPage: React.FC = () => {
  const { state, t, isBuyingHouse } = useApp();
  const bn = state.language === 'bn';
  const tr = (en: string, bnText: string) => (bn ? bnText : en);
  const [input, setInput] = useState('');
  const [typing, setTyping] = useState(false);
  const [sourceModal, setSourceModal] = useState<CopilotRagCard | null>(null);
  const timerRef = useRef<number | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const liveDeficit = state.switchInputs.deficitKg;

  const [messages, setMessages] = useState<ChatMessage[]>(() => {
    const init = matchCopilotAnswer(SUGGESTED_PROMPTS[0], liveDeficit);
    return [
      { id: 'init-user', sender: 'user', text: SUGGESTED_PROMPTS[0] },
      { id: 'init-bot', sender: 'assistant', text: init.summary, payload: init },
    ];
  });

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, typing]);

  useEffect(() => {
    return () => {
      if (timerRef.current) window.clearTimeout(timerRef.current);
    };
  }, []);

  const askQuestion = (question: string) => {
    const trimmed = question.trim();
    if (!trimmed || typing) return;

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      sender: 'user',
      text: trimmed,
    };
    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setTyping(true);

    if (state.apiMode === 'live') {
      void queryCopilot(trimmed).then((result) => {
        const payload: CopilotResponsePayload = result.ok
          ? {
              summary: result.body.summary,
              verdict: result.body.verdict,
              directive: result.body.directive,
              sql: {
                templateName: result.body.sql.template_name,
                columns: result.body.sql.columns,
                rows: result.body.sql.rows,
              },
              rag: result.body.rag
                ? {
                    clauseId: result.body.rag.clause_id,
                    documentName: result.body.rag.document_name,
                    page: result.body.rag.page,
                    excerpt: result.body.rag.excerpt,
                    fullSourceText: result.body.rag.full_source_text,
                  }
                : {
                    clauseId: 'No citation',
                    documentName: 'No indexed clause',
                    page: 0,
                    excerpt: 'No contract clause was cited for this answer.',
                    fullSourceText: '',
                  },
              outOfScope: result.body.verdict === 'OUT_OF_SCOPE',
            }
          : {
              summary: 'The copilot API did not answer. No sample answer was substituted.',
              verdict: 'OUT_OF_SCOPE',
              directive: 'ASK_USER',
              sql: { templateName: 'api_unavailable', columns: ['Status'], rows: [['No live answer']] },
              rag: {
                clauseId: 'No citation',
                documentName: 'No indexed clause',
                page: 0,
                excerpt: 'No contract clause was cited.',
                fullSourceText: '',
              },
              outOfScope: true,
            };
        setMessages((prev) => [
          ...prev,
          {
            id: `a-${Date.now()}`,
            sender: 'assistant',
            text: payload.summary,
            payload,
          },
        ]);
        setTyping(false);
      });
      return;
    }

    timerRef.current = window.setTimeout(() => {
      const payload = matchCopilotAnswer(trimmed, state.switchInputs.deficitKg);
      const botMsg: ChatMessage = {
        id: `a-${Date.now()}`,
        sender: 'assistant',
        text: isBuyingHouse && payload.buyingHouseSummary ? payload.buyingHouseSummary : payload.summary,
        payload,
      };
      setMessages((prev) => [...prev, botMsg]);
      setTyping(false);
    }, 360);
  };

  return (
    <div className="space-y-4">
      {/* Guardrail Chips Banner */}
      <Card padding="sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="teal" icon={<Lock className="w-3.5 h-3.5" />}>
              {tr(
                'PII and unit prices redacted before LLM call',
                'এলএলএম কলের আগে ব্যক্তিগত তথ্য ও দর গোপন করা হয়',
              )}
            </Badge>
            <Badge variant="navy" icon={<ShieldCheck className="w-3.5 h-3.5" />}>
              {tr('factory_id RBAC enforced', 'factory_id আরবিএসি সক্রিয়')}
            </Badge>
          </div>
          <span className="text-xs text-slate-600">
            {tr(
              'Read-Only Parameterized SQL + ChromaDB Contract RAG',
              'রিড-অনলি প্যারামিটারাইজড এসকিউএল + কন্ট্রাক্ট RAG',
            )}
          </span>
        </div>
      </Card>

      {/* Suggested Prompts */}
      <div className="flex flex-wrap gap-2" aria-label="Suggested prompts">
        {SUGGESTED_PROMPTS.map((prompt) => (
          <button
            key={prompt}
            type="button"
            onClick={() => askQuestion(prompt)}
            className="px-3 py-1.5 rounded-full text-xs font-medium bg-white border border-slate-300 text-slate-700 hover:border-teal-500 hover:text-teal-800 transition-colors"
          >
            {prompt}
          </button>
        ))}
      </div>

      {/* Chat Thread */}
      <div className="space-y-4 max-h-[540px] overflow-y-auto pr-1">
        {messages.map((msg) =>
          msg.sender === 'user' ? (
            <div key={msg.id} className="flex justify-end">
              <div className="max-w-xl rounded-2xl rounded-br-sm bg-[#0B1530] text-white px-4 py-2.5 text-sm shadow-sm">
                {msg.text}
              </div>
            </div>
          ) : (
            <div key={msg.id} className="space-y-3">
              <Card className="border-l-4 border-l-teal-500">
                <p className="text-sm text-slate-800 leading-relaxed">{msg.text}</p>

                {msg.payload && (
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 mt-4">
                    {/* Card 1: Exact Figures (Parameterized SQL) */}
                    <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 space-y-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 text-xs font-bold text-slate-900">
                          <Database className="w-4 h-4 text-teal-600" aria-hidden="true" />
                          <span>{tr('Exact figures (Parameterized SQL)', 'নির্ভুল তথ্য (প্যারামিটারাইজড এসকিউএল)')}</span>
                        </div>
                        <Badge variant="neutral" className="font-mono text-[11px]">
                          query template: {msg.payload.sql.templateName}
                        </Badge>
                      </div>
                      <div className="overflow-x-auto">
                        <table className="w-full text-left text-xs border-collapse">
                          <thead>
                            <tr className="border-b border-slate-200 text-slate-500">
                              {msg.payload.sql.columns.map((col) => (
                                <th key={col} className="py-1.5 pr-3 font-semibold whitespace-nowrap">
                                  {col}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-200/70">
                            {msg.payload.sql.rows.map((row, idx) => (
                              <tr key={idx} className="text-slate-800">
                                {row.map((cell, cIdx) => {
                                  const cellStr = String(cell);
                                  const maskMoney = isBuyingHouse && cellStr.includes('$');
                                  return (
                                    <td key={cIdx} className="py-1.5 pr-3 tabular-nums">
                                      {maskMoney ? t.hiddenPrivacy : cellStr}
                                    </td>
                                  );
                                })}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>

                    {/* Card 2: Contract Clauses (RAG) */}
                    <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 flex flex-col justify-between gap-3">
                      <div className="space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5 text-xs font-bold text-slate-900">
                            <FileText className="w-4 h-4 text-[#0B1530]" aria-hidden="true" />
                            <span>{tr('Contract clauses (RAG)', 'চুক্তির ধারা (RAG)')}</span>
                          </div>
                          <Badge variant="teal">{msg.payload.rag.clauseId}</Badge>
                        </div>
                        <p className="text-xs text-slate-700 leading-relaxed">
                          &ldquo;{msg.payload.rag.excerpt}&rdquo;
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-200 text-[11px] text-slate-500">
                        <span className="truncate">
                          {msg.payload.rag.documentName} · p. {msg.payload.rag.page}
                        </span>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => setSourceModal(msg.payload!.rag)}
                          icon={<BookOpen className="w-3.5 h-3.5" />}
                        >
                          {t.buttons.viewSource}
                        </Button>
                      </div>
                    </div>
                  </div>
                )}
              </Card>
            </div>
          )
        )}

        {typing && (
          <Card className="w-fit px-4 py-2.5">
            <span className="text-xs font-medium text-slate-600 animate-pulse">
              {tr(
                'Running parameterized SQL & contract RAG lookup...',
                'প্যারামিটারাইজড এসকিউএল ও চুক্তি অনুসন্ধান চলছে...',
              )}
            </span>
          </Card>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input Bar */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          askQuestion(input);
        }}
        className="flex items-center gap-2 bg-white p-2.5 rounded-xl border border-slate-200 shadow-sm"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={tr(
            'Ask about PO #409 deficit, Supplier B OTIF, §7.2 penalty, or LC expiry...',
            'পিও #৪০৯ ঘাটতি, সাপ্লায়ার বি ওটিআইএফ, §৭.২ জরিমানা বা এলসি মেয়াদ জানতে চান...',
          )}
          aria-label="Ask SupplyChain Guardian Copilot"
          className="flex-1 px-3 py-2 text-sm bg-transparent focus:outline-none"
        />
        <Button type="submit" disabled={!input.trim() || typing} icon={<Send className="w-4 h-4" />}>
          {tr('Ask', 'জিজ্ঞাসা করুন')}
        </Button>
      </form>

      {/* View Source Modal */}
      <Modal
        open={Boolean(sourceModal)}
        onClose={() => setSourceModal(null)}
        title={sourceModal ? `${sourceModal.clauseId} — Source Citation` : ''}
      >
        {sourceModal && (
          <div className="space-y-3 text-xs text-slate-700">
            <div className="flex flex-wrap items-center justify-between gap-2 bg-slate-50 p-2.5 rounded-lg border border-slate-200">
              <span className="font-semibold text-slate-900">{sourceModal.documentName}</span>
              <Badge variant="navy">Page {sourceModal.page}</Badge>
            </div>
            <p className="leading-relaxed bg-amber-50/70 border border-amber-200 rounded-lg p-3.5 text-slate-800">
              {sourceModal.fullSourceText}
            </p>
            <div className="flex justify-end">
              <Button size="sm" onClick={() => setSourceModal(null)}>
                Close
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
};
