import { useCallback, useEffect, useRef, useState } from 'react'
import { AlertTriangle, BookOpen, CheckCircle2, ClipboardPaste, Database, FileUp, Layers, RefreshCw, Search, Trash2, UploadCloud } from 'lucide-react'
import { api } from '../../services/api'
import type { Chapter, Subject } from '../../types'

interface Doc {
  id: string
  title: string
  source_type: string
  standard: number
  subject_id: string | null
  chapter_id: string | null
  status: string
  chunk_count: number
  is_enabled: boolean
  file_name: string
  error_message: string
  created_at: string | null
}

const STATUS_STYLE: Record<string, string> = {
  pending: 'bg-slate-100 text-slate-600',
  processing: 'bg-amber-100 text-amber-700',
  completed: 'bg-green-100 text-green-700',
  failed: 'bg-red-100 text-red-600',
}

interface BulkChapter {
  id: string; number: number; name_gu: string; name_en: string | null
  has_textbook: boolean; has_notes: boolean; doc_count: number
}
interface BulkSubject { id: string; name_gu: string; name_en: string; chapters: BulkChapter[] }
interface BulkMatch {
  file: string; chapter_id: string | null; chapter_number: number | null
  chapter_name_gu: string | null; subject_id: string | null; subject_name_gu: string | null
  confidence: number; confident: boolean
}
interface BulkResult { file: string | null; ok: boolean; chunks: number; error: string | null; retired_docs: number }
interface CoverageChapter { id: string; number: number; name_gu: string; subject_gu: string; textbook_chunks: number }
interface Coverage { total_chapters: number; textbook_chapters: number; chapters: CoverageChapter[] }

export default function AdminKnowledge() {
  const [docs, setDocs] = useState<Doc[]>([])
  const [subjects, setSubjects] = useState<Subject[]>([])
  const [chapters, setChapters] = useState<Chapter[]>([])
  const [form, setForm] = useState({
    title: '',
    standard: 10,
    subject_id: '',
    chapter_id: '',
    source_type: 'curated',
  })
  const [busy, setBusy] = useState(false)
  const [mode, setMode] = useState<'file' | 'text'>('file')
  const [pastedText, setPastedText] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [searchResults, setSearchResults] = useState<any[]>([])
  const fileRef = useRef<HTMLInputElement>(null)

  // ---- Bulk textbook import state
  const [candidates, setCandidates] = useState<BulkSubject[]>([])
  const [bulkFiles, setBulkFiles] = useState<File[]>([])
  const [bulkMatches, setBulkMatches] = useState<BulkMatch[]>([])
  const [matching, setMatching] = useState(false)
  const [importing, setImporting] = useState(false)
  const [bulkResults, setBulkResults] = useState<BulkResult[]>([])
  const [coverage, setCoverage] = useState<Coverage | null>(null)
  const bulkRef = useRef<HTMLInputElement>(null)

  const loadBulkMeta = useCallback(() => {
    api<{ subjects: BulkSubject[] }>('/api/admin/bulk/candidates?standard=10')
      .then((r) => setCandidates(r.subjects)).catch(() => {})
    api<Coverage>('/api/admin/bulk/coverage?standard=10')
      .then(setCoverage).catch(() => {})
  }, [])

  const pickBulkFiles = async (files: FileList | null) => {
    const arr = Array.from(files || []).filter((f) => /\.(pdf|txt|md|docx)$/i.test(f.name))
    setBulkFiles(arr); setBulkResults([])
    if (!arr.length) { setBulkMatches([]); return }
    setMatching(true)
    try {
      const r = await api<{ matches: BulkMatch[] }>('/api/admin/bulk/match', {
        method: 'POST',
        body: JSON.stringify({ files: arr.map((f) => f.name), standard: 10 }),
      })
      setBulkMatches(r.matches)
    } catch (e: any) {
      alert(e.message)
    } finally {
      setMatching(false)
    }
  }

  const setChapterOverride = (idx: number, chapterId: string) => {
    setBulkMatches((ms) => ms.map((m, j) => {
      if (j !== idx) return m
      if (!chapterId) {
        return { ...m, chapter_id: null, chapter_number: null, chapter_name_gu: null, subject_id: null, subject_name_gu: null, confident: false }
      }
      for (const s of candidates) {
        const ch = s.chapters.find((c) => c.id === chapterId)
        if (ch) {
          return { ...m, chapter_id: chapterId, chapter_number: ch.number, chapter_name_gu: ch.name_gu, subject_id: s.id, subject_name_gu: s.name_gu, confident: true }
        }
      }
      return m
    }))
  }

  const runBulkImport = async () => {
    const pairs = bulkFiles
      .map((f, i) => ({ f, id: bulkMatches[i]?.chapter_id || null }))
      .filter((p): p is { f: File; id: string } => !!p.id)
    if (!pairs.length) {
      alert('દરેક ફાઇલને પ્રકરણ ફાળવો, પછી આયાત કરો.')
      return
    }
    if (!confirm(`${pairs.length} ફાઇલ આયાત થશે. જે પ્રકરણોમાં પાઠ્યપુસ્તક છે તે સ્કિપ થશે. ચાલુ રાખવું?`)) return
    setImporting(true); setBulkResults([])
    try {
      const fd = new FormData()
      const ids: string[] = []
      pairs.forEach((p) => { fd.append('files', p.f); ids.push(p.id) })
      fd.append('chapter_ids', JSON.stringify(ids))
      fd.append('standard', '10')
      fd.append('doc_type', 'textbook')
      fd.append('replace', 'true')
      const r = await api<{ succeeded: number; results: BulkResult[] }>('/api/admin/bulk/ingest', {
        method: 'POST', body: fd,
      })
      setBulkResults(r.results)
      loadBulkMeta(); load()
    } catch (e: any) {
      alert(e.message)
    } finally {
      setImporting(false)
    }
  }

  const load = useCallback(() => {
    api<{ documents: Doc[] }>('/api/admin/knowledge')
      .then((r) => setDocs(r.documents))
      .catch(() => {})
  }, [])

  useEffect(() => {
    load()
    loadBulkMeta()
    api<{ subjects: Subject[] }>('/api/subjects').then((r) => setSubjects(r.subjects)).catch(() => {})
  }, [load, loadBulkMeta])

  useEffect(() => {
    if (!form.subject_id) return setChapters([])
    api<{ chapters: Chapter[] }>(`/api/subjects/${form.subject_id}/chapters`)
      .then((r) => setChapters(r.chapters))
      .catch(() => {})
  }, [form.subject_id])

  const upload = async (file: File) => {
    setBusy(true)
    const fd = new FormData()
    fd.append('file', file)
    fd.append('title', form.title || file.name)
    fd.append('standard', String(form.standard))
    if (form.subject_id) fd.append('subject_id', form.subject_id)
    if (form.chapter_id) fd.append('chapter_id', form.chapter_id)
    fd.append('source_type', form.source_type)
    try {
      await api('/api/admin/knowledge/upload', { method: 'POST', body: fd })
      setForm({ ...form, title: '' })
      load()
    } catch (e: any) {
      alert(e.message)
    } finally {
      setBusy(false)
    }
  }

  const uploadText = async () => {
    if (pastedText.trim().length < 50) {
      alert('ઓછામાં ઓછું 50 અક્ષરોનું લખાણ આપો.')
      return
    }
    setBusy(true)
    try {
      await api('/api/admin/knowledge/text', {
        method: 'POST',
        body: JSON.stringify({
          text: pastedText,
          title: form.title || 'Pasted text',
          standard: form.standard,
          subject_id: form.subject_id || null,
          chapter_id: form.chapter_id || null,
          source_type: form.source_type,
        }),
      })
      setPastedText('')
      setForm({ ...form, title: '' })
      load()
    } catch (e: any) {
      alert(e.message)
    } finally {
      setBusy(false)
    }
  }

  const reprocess = async (id: string) => {
    setBusy(true)
    try {
      await api(`/api/admin/knowledge/${id}/reprocess`, { method: 'POST' })
      load()
    } catch (e: any) {
      alert(e.message)
    } finally {
      setBusy(false)
    }
  }

  const toggle = async (doc: Doc) => {
    await api(`/api/admin/knowledge/${doc.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ is_enabled: !doc.is_enabled }),
    })
    load()
  }

  const remove = async (id: string) => {
    if (!confirm('દસ્તાવેજ અને બધી છૂંકીઓ ડિલીટ થશે. ચાલુ રાખવું?')) return
    await api(`/api/admin/knowledge/${id}`, { method: 'DELETE' })
    load()
  }

  const search = async () => {
    if (!searchQuery.trim()) return
    const r = await api<{ results: any[] }>('/api/admin/knowledge/search', {
      method: 'POST',
      body: JSON.stringify({ query: searchQuery, standard: null, top_k: 5 }),
    })
    setSearchResults(r.results)
  }

  return (
    <div className="p-4 md:p-6 space-y-4">
      <h1 className="text-lg font-bold text-navy-900">જ્ઞાન કોશ (Knowledge Base)</h1>

      {/* Textbook coverage */}
      {coverage && (
        <div className="bg-white rounded-2xl shadow-card p-4">
          <div className="flex items-center justify-between text-sm">
            <div className="font-semibold text-navy-900">પાઠ્યપુસ્તક કવરેજ (ધોરણ 10)</div>
            <div className="text-navy-500">
              {coverage.textbook_chapters}/{coverage.total_chapters} પ્રકરણ પાઠ્યપુસ્તક સાથે
            </div>
          </div>
          <div className="mt-2 h-2 rounded-full bg-navy-50 overflow-hidden">
            <div
              className="h-full bg-brand-blue transition-all"
              style={{ width: `${coverage.total_chapters ? Math.round((100 * coverage.textbook_chapters) / coverage.total_chapters) : 0}%` }}
            />
          </div>
        </div>
      )}

      {/* Bulk textbook import */}
      <div className="bg-white rounded-2xl shadow-card p-4 space-y-3">
        <div className="flex items-center gap-2">
          <Layers size={18} className="text-brand-blue" />
          <div className="font-semibold text-navy-900 text-sm">બલ્ક આયાત — પાઠ્યપુસ્તક PDFs</div>
        </div>
        <p className="text-xs text-navy-400">
          ફાઇલના નામમાં વિષય અને પ્રકરણ નંબર હોવો જોઈએ (દા.ત.{' '}
          <span className="font-mono">Science-CH-10.pdf</span>). સિસ્ટમ આપોઆપ પ્રકરણ શોધી લેશે —
          જરૂર પડે તો નીચેથી બદલી શકાય. દરેક PDFમાં ફક્ત એક જ પ્રકરણ હોવું જોઈએ. અપલોડ થતાં
          જૂની AI નોંધો બંધ થઈ જશે (ડિલીટ નહીં).
        </p>
        <input
          ref={bulkRef}
          type="file"
          hidden
          multiple
          accept=".pdf,.txt,.md,.docx"
          onChange={(e) => pickBulkFiles(e.target.files)}
        />
        <div className="flex flex-wrap items-center gap-3">
          <button
            onClick={() => bulkRef.current?.click()}
            disabled={importing}
            className="flex items-center gap-2 rounded-xl bg-navy-900 text-white px-4 py-2 text-sm font-semibold disabled:opacity-50"
          >
            <UploadCloud size={16} /> ફાઇલ્સ પસંદ કરો
          </button>
          {bulkFiles.length > 0 && <span className="text-xs text-navy-500">{bulkFiles.length} ફાઇલ પસંદ</span>}
          <button
            onClick={runBulkImport}
            disabled={importing || matching || !bulkMatches.some((m) => m.chapter_id)}
            className="flex items-center gap-2 rounded-xl bg-brand-blue text-white px-4 py-2 text-sm font-semibold disabled:opacity-50"
          >
            <BookOpen size={16} /> {importing ? 'આયાત ચાલુ…' : 'આયાત કરો'}
          </button>
          {matching && <span className="text-xs text-navy-400">પ્રકરણ શોધાય છે…</span>}
        </div>

        {bulkMatches.length > 0 && (
          <div className="space-y-1.5">
            {bulkMatches.map((m, i) => (
              <div key={i} className="flex flex-wrap items-center gap-2 rounded-xl border border-navy-100 px-3 py-2 text-xs">
                {m.confident
                  ? <CheckCircle2 size={14} className="text-green-500 shrink-0" />
                  : <AlertTriangle size={14} className="text-amber-500 shrink-0" />}
                <span className="font-mono text-navy-700 max-w-[180px] truncate" title={m.file}>{m.file}</span>
                <span className="text-navy-300">→</span>
                <select
                  value={m.chapter_id || ''}
                  onChange={(e) => setChapterOverride(i, e.target.value)}
                  className="flex-1 min-w-[180px] rounded-lg border border-navy-100 px-2 py-1.5 bg-white"
                >
                  <option value="">— પ્રકરણ પસંદ કરો —</option>
                  {candidates.map((s) => (
                    <optgroup key={s.id} label={s.name_gu}>
                      {s.chapters.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.number}. {c.name_gu}{c.has_textbook ? ' ✓' : ''}
                        </option>
                      ))}
                    </optgroup>
                  ))}
                </select>
                {m.chapter_id &&
                  candidates.find((s) => s.id === m.subject_id)?.chapters.find((c) => c.id === m.chapter_id)?.has_textbook && (
                    <span className="text-amber-600">પહેલેથી છે — સ્કિપ થશે</span>
                  )}
                <span className={m.confident ? 'text-green-600' : 'text-amber-600'}>{m.confidence}</span>
              </div>
            ))}
          </div>
        )}

        {bulkResults.length > 0 && (
          <div className="space-y-1">
            {bulkResults.map((r, i) => (
              <div key={i} className={`rounded-xl px-3 py-2 text-xs ${r.ok ? 'bg-green-50 text-green-700' : 'bg-red-50 text-red-600'}`}>
                {r.ok
                  ? `✓ ${r.file}: ${r.chunks} છૂંકીઓ${r.retired_docs ? `, ${r.retired_docs} જૂના દસ્તાવેજ બંધ` : ''}`
                  : `✗ ${r.file}: ${r.error}`}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Upload */}
      <div className="bg-white rounded-2xl shadow-card p-4 space-y-3">
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          <div className="col-span-2">
            <label className="text-xs text-navy-500">શીર્ષક</label>
            <input
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
              placeholder="દા.ત. વિજ્ઞાન પ્રકરણ 10 નોટ્સ"
              className="mt-1 w-full rounded-lg border border-navy-100 px-2 py-2 text-sm"
            />
          </div>
          <div>
            <label className="text-xs text-navy-500">ધોરણ</label>
            <select
              value={form.standard}
              onChange={(e) => setForm({ ...form, standard: +e.target.value })}
              className="mt-1 w-full rounded-lg border border-navy-100 px-2 py-2 text-sm bg-white"
            >
              <option value={10}>ધોરણ 10</option>
            </select>
          </div>
          <div>
            <label className="text-xs text-navy-500">વિષય</label>
            <select
              value={form.subject_id}
              onChange={(e) => setForm({ ...form, subject_id: e.target.value, chapter_id: '' })}
              className="mt-1 w-full rounded-lg border border-navy-100 px-2 py-2 text-sm bg-white"
            >
              <option value="">— પસંદ કરો —</option>
              {subjects
                .filter((s) => s.standard === form.standard)
                .map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name_gu}
                  </option>
                ))}
            </select>
          </div>
          <div>
            <label className="text-xs text-navy-500">પ્રકરણ</label>
            <select
              value={form.chapter_id}
              onChange={(e) => setForm({ ...form, chapter_id: e.target.value })}
              disabled={!chapters.length}
              className="mt-1 w-full rounded-lg border border-navy-100 px-2 py-2 text-sm bg-white disabled:opacity-50"
            >
              <option value="">— પસંદ કરો —</option>
              {chapters.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.number}. {c.name_gu}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={form.source_type}
            onChange={(e) => setForm({ ...form, source_type: e.target.value })}
            className="rounded-lg border border-navy-100 px-2 py-2 text-sm bg-white"
          >
            <option value="gseb">GSEB સત્તાવાર</option>
            <option value="textbook">પાઠ્યપુસ્તક</option>
            <option value="question_bank">પ્રશ્નબેંક</option>
            <option value="curated">ક્યૂરેટેડ</option>
            <option value="demo">ડેમો</option>
          </select>
          <div className="flex rounded-xl bg-navy-50 p-1 text-xs font-semibold">
            <button
              onClick={() => setMode('file')}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-2 ${mode === 'file' ? 'bg-white shadow-sm text-navy-900' : 'text-navy-400'}`}
            >
              <FileUp size={13} /> ફાઇલ
            </button>
            <button
              onClick={() => setMode('text')}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-2 ${mode === 'text' ? 'bg-white shadow-sm text-navy-900' : 'text-navy-400'}`}
            >
              <ClipboardPaste size={13} /> લખાણ
            </button>
          </div>
          {mode === 'file' ? (
            <>
              <input
                ref={fileRef}
                type="file"
                hidden
                accept=".pdf,.txt,.md,.docx"
                onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])}
              />
              <button
                onClick={() => fileRef.current?.click()}
                disabled={busy}
                className="flex items-center gap-2 rounded-xl bg-brand-blue text-white px-4 py-2 text-sm font-semibold disabled:opacity-50"
              >
                <UploadCloud size={16} /> {busy ? 'પ્રક્રિયા ચાલુ…' : 'દસ્તાવેજ અપલોડ કરો'}
              </button>
              <span className="text-[11px] text-navy-400">PDF, TXT, MD, DOCX — ઓટોમેટિક છૂંકીંગ + embeddings</span>
            </>
          ) : (
            <>
              <button
                onClick={uploadText}
                disabled={busy}
                className="flex items-center gap-2 rounded-xl bg-brand-blue text-white px-4 py-2 text-sm font-semibold disabled:opacity-50"
              >
                <ClipboardPaste size={16} /> {busy ? 'પ્રક્રિયા ચાલુ…' : 'લખાણ ઉમેરો'}
              </button>
              <span className="text-[11px] text-navy-400">સિલેબસ / નોંધ / સાર સીધું પેસ્ટ કરો</span>
            </>
          )}
        </div>
        {mode === 'text' && (
          <textarea
            value={pastedText}
            onChange={(e) => setPastedText(e.target.value)}
            rows={6}
            placeholder="અહીં પ્રકરણનું લખાણ, સિલેબસ સાર અથવા નોંધ પેસ્ટ કરો…"
            className="w-full rounded-xl border border-navy-100 px-3 py-2 text-sm"
          />
        )}
      </div>

      {/* Semantic search */}
      <div className="bg-white rounded-2xl shadow-card p-4">
        <div className="flex gap-2">
          <div className="flex-1 flex items-center gap-2 rounded-xl border border-navy-100 px-3">
            <Search size={15} className="text-navy-300" />
            <input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && search()}
              placeholder="જ્ઞાન કોશમાં શું છે તે ચકાસો (semantic search)…"
              className="flex-1 py-2 text-sm outline-none"
            />
          </div>
          <button onClick={search} className="rounded-xl bg-navy-900 text-white px-4 text-sm font-semibold">
            શોધો
          </button>
        </div>
        {searchResults.length > 0 && (
          <div className="mt-3 space-y-2">
            {searchResults.map((r, i) => (
              <div key={i} className="rounded-xl bg-navy-50 px-3 py-2 text-xs">
                <div className="font-semibold text-navy-700">
                  ધોરણ {r.standard} · {r.subject_name_gu} · {r.chapter_name_gu}
                  {r.page_number ? ` · પાનું ${r.page_number}` : ''}{' '}
                  <span className="text-navy-400">(distance: {Number(r.distance).toFixed(3)})</span>
                </div>
                <div className="text-navy-600 line-clamp-2 mt-0.5">{r.content.slice(0, 180)}…</div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Documents list */}
      <div className="space-y-2">
        {docs.map((d) => (
          <div key={d.id} className="bg-white rounded-2xl shadow-card p-4 flex flex-wrap items-center gap-3">
            <Database size={18} className="text-brand-blue shrink-0" />
            <div className="flex-1 min-w-[200px]">
              <div className="text-sm font-semibold text-navy-900">{d.title}</div>
              <div className="text-[11px] text-navy-400">
                ધોરણ {d.standard} · {d.chunk_count} છૂંકીઓ · {d.source_type} ·{' '}
                {d.created_at ? new Date(d.created_at).toLocaleDateString('gu-IN') : ''}
                {d.error_message && <span className="text-red-400"> · {d.error_message.slice(0, 60)}</span>}
              </div>
            </div>
            <span className={`rounded-full px-2.5 py-1 text-[11px] font-bold ${STATUS_STYLE[d.status] || ''}`}>
              {d.status}
            </span>
            <button
              onClick={() => toggle(d)}
              className={`rounded-full px-2.5 py-1 text-[11px] font-bold ${
                d.is_enabled ? 'bg-navy-50 text-navy-600' : 'bg-slate-100 text-slate-400'
              }`}
            >
              {d.is_enabled ? 'ચાલુ' : 'બંધ'}
            </button>
            <button onClick={() => reprocess(d.id)} className="p-2 rounded-lg text-navy-400 hover:bg-navy-50" title="ફરી પ્રોસેસ">
              <RefreshCw size={15} />
            </button>
            <button onClick={() => remove(d.id)} className="p-2 rounded-lg text-red-400 hover:bg-red-50">
              <Trash2 size={15} />
            </button>
          </div>
        ))}
        {docs.length === 0 && (
          <div className="text-center text-sm text-navy-400 bg-white rounded-2xl p-8 shadow-card">
            હજી કોઈ દસ્તાવેજ નથી. ઉપરથી અપલોડ કરો.
          </div>
        )}
      </div>
    </div>
  )
}
