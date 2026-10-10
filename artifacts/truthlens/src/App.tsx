import { type FormEvent, type ReactNode, useRef, useState } from 'react';
import { QueryClient, QueryClientProvider, useQueryClient } from '@tanstack/react-query';
import { Link, Route, Switch, useLocation, useRoute } from 'wouter';
import {
  Activity, ArrowDownRight, ArrowLeft, ArrowRight, BookOpen, Check, CircleHelp,
  ExternalLink, FileSpreadsheet, FileText, Info, Link2, LoaderCircle, Microscope,
  Search, ShieldCheck, Trash2, Upload, X,
} from 'lucide-react';
import {
  Verdict, VerificationMode,
  useHealthCheck, useVerifyClaim,
  useListVerificationHistory, getListVerificationHistoryQueryKey,
  useGetVerificationHistoryItem, getGetVerificationHistoryItemQueryKey,
  useDeleteVerificationHistoryItem,
  useGetResearchStatus, getGetResearchStatusQueryKey,
  useEvaluateResearchDataset,
} from '@workspace/api-client-react';
import type {
  ClaimResult, EvidenceSource, ResearchEvaluation, VerificationResult, VerificationSummary,
} from '@workspace/api-client-react';
import NotFound from '@/pages/not-found';
import { ErrorBoundary } from '@/components/error-boundary';

const queryClient = new QueryClient();
const verdicts = [Verdict.Supported, Verdict.Contradicted, Verdict.Mixed_Evidence, Verdict.Insufficient_Evidence];

function verdictClass(verdict: string) {
  return verdict.toLowerCase().replaceAll(' ', '-');
}

function readableMode(mode: string) {
  return mode === VerificationMode.hybrid ? 'API + TF-IDF evidence ranking' : 'API-only';
}

function dateLabel(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium', timeStyle: 'short',
  }).format(date);
}

function Shell({ children }: { children: ReactNode }) {
  const [location] = useLocation();
  const health = useHealthCheck();
  const links = [
    { href: '/', label: 'Verify' },
    { href: '/history', label: 'History' },
    { href: '/research', label: 'Research' },
    { href: '/about', label: 'About' },
  ];
  return (
    <div className="app-shell">
      <header className="topbar">
        <Link href="/" className="brand" aria-label="TruthLens home" data-testid="link-home">
          <span className="brand-mark"><ShieldCheck aria-hidden="true" /></span>
          <span>truthlens</span>
        </Link>
        <nav className="nav" aria-label="Main navigation">
          {links.map((item) => (
            <Link key={item.href} href={item.href} className={location === item.href ? 'active' : ''} data-testid={`link-nav-${item.label.toLowerCase()}`}>
              {item.label}
            </Link>
          ))}
        </nav>
        <div className="health" aria-live="polite" data-testid="status-api-health">
          <span className="health-dot" style={{ background: health.isError ? '#ba665b' : health.isLoading ? '#c08b48' : '#46816e' }} />
          {health.isLoading ? 'CONNECTING' : health.isError ? 'API UNAVAILABLE' : 'API CONNECTED'}
        </div>
      </header>
      <main className="main">{children}</main>
      <footer className="footer">
        <span>TruthLens is a research prototype. Treat every result as a starting point.</span>
        <span className="footer-note">GROUNDING ≠ CERTAINTY</span>
      </footer>
    </div>
  );
}

function VerdictBadge({ verdict }: { verdict: string }) {
  return <span className={`verdict ${verdictClass(verdict)}`} data-testid={`status-verdict-${verdictClass(verdict)}`}>{verdict}</span>;
}

function ResultView({ result }: { result: VerificationResult }) {
  const [copied, setCopied] = useState(false);
  const copyResultLink = async () => {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}/history/${result.id}`);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };
  const selectedVerdict = result.mode === VerificationMode.hybrid ? result.hybridVerdict : result.apiVerdict;
  return (
    <section className="result" aria-label="Verification result" data-testid={`section-verification-result-${result.id}`}>
      <div className="panel result-top">
        <div>
          <div className="eyebrow">Verification · {dateLabel(result.createdAt)}</div>
          <div className="verdict-pair">
            <div className="mini-verdict"><strong>API-ONLY VERDICT</strong>{result.apiVerdict}</div>
            <div className="mini-verdict"><strong>API + TF-IDF VERDICT</strong>{result.hybridVerdict}</div>
          </div>
          <p className="result-summary">{result.summary}</p>
          <div className="history-sub" style={{ marginTop: 15 }}>
            <span>Method used: {readableMode(result.mode)}</span>
            <span>Saved as #{result.id}</span>
            <span>Input type: {result.inputType}</span>
          </div>
        </div>
        <div style={{ display: 'grid', justifyItems: 'start', gap: 12 }}>
          <VerdictBadge verdict={selectedVerdict} />
          <button className="text-btn" onClick={copyResultLink} type="button" data-testid="button-copy-result-link">
            {copied ? <Check size={15} /> : <Link2 size={15} />}{copied ? 'Copied' : 'Copy saved link'}
          </button>
        </div>
      </div>
      <div className="claims-wrap">
        <div className="section-head" style={{ marginTop: 26 }}>
          <div><div className="eyebrow">What was checked</div><h2>Claim breakdown</h2></div>
          <span className="mono" style={{ color: '#78847c', fontSize: 11 }}>{result.claims.length} {result.claims.length === 1 ? 'claim' : 'claims'}</span>
        </div>
        {result.claims.length === 0 ? (
          <div className="panel empty-state"><div className="empty-mark"><CircleHelp size={22} /></div><h3>No extracted claims</h3><p>The service returned an overall assessment but no claim-level breakdown for this input.</p></div>
        ) : result.claims.map((claim, index) => <ClaimCard key={`${claim.claim}-${index}`} claim={claim} index={index} />)}
      </div>
    </section>
  );
}

function ClaimCard({ claim, index }: { claim: ClaimResult; index: number }) {
  return (
    <article className="panel claim-card" data-testid={`card-claim-${index}`}>
      <div className="eyebrow">Claim {String(index + 1).padStart(2, '0')}</div>
      <h3 className="claim-title">{claim.claim}</h3>
      <div className="verdict-pair">
        <div className="mini-verdict"><strong>API-ONLY</strong>{claim.apiVerdict}</div>
        <div className="mini-verdict"><strong>API + TF-IDF</strong>{claim.hybridVerdict}</div>
      </div>
      <p style={{ marginTop: 15 }}>{claim.rationale}</p>
      <div className="finding-grid">
        <div className="finding"><strong>Supporting findings</strong>{claim.supportingFindings.length ? <ul style={{ paddingLeft: 17, margin: 0 }}>{claim.supportingFindings.map((finding, i) => <li key={`${finding}-${i}`}>{finding}</li>)}</ul> : 'No supporting findings returned.'}</div>
        <div className="finding contra"><strong>Contradicting findings</strong>{claim.contradictingFindings.length ? <ul style={{ paddingLeft: 17, margin: 0 }}>{claim.contradictingFindings.map((finding, i) => <li key={`${finding}-${i}`}>{finding}</li>)}</ul> : 'No contradicting findings returned.'}</div>
      </div>
      <div className="evidence-head"><h4>Evidence sources</h4><span className="mono" style={{ fontSize: 10, color: '#849087' }}>SEARCH GROUNDING ≠ SIMILARITY</span></div>
      {claim.evidence.length ? claim.evidence.map((source, i) => <Evidence source={source} key={`${source.url}-${i}`} />) : <p style={{ fontSize: 12 }}>No evidence sources were returned for this claim.</p>}
    </article>
  );
}

function Evidence({ source }: { source: EvidenceSource }) {
  return (
    <div className="source" data-testid={`evidence-source-${source.title.slice(0, 24).replaceAll(' ', '-').toLowerCase()}`}>
      <div>
        <a className="source-title" href={source.url} target="_blank" rel="noreferrer">{source.title} <ExternalLink size={12} style={{ display: 'inline', verticalAlign: '-2px' }} /></a>
        <p className="source-snippet">{source.snippet}</p>
        <div className="source-meta">{source.stanceSummary}</div>
        {source.mlSimilarityScore !== null && (
          <div className="source-meta">TF-IDF similarity · {Math.round(source.mlSimilarityScore * 100)}%
            <span className="bar" aria-label={`TF-IDF similarity ${Math.round(source.mlSimilarityScore * 100)} percent`}><i style={{ width: `${Math.max(0, Math.min(100, source.mlSimilarityScore * 100))}%` }} /></span>
          </div>
        )}
      </div>
      <span className="stance">{source.stance}</span>
    </div>
  );
}

function HomePage() {
  const [input, setInput] = useState('');
  const [mode, setMode] = useState<string>(VerificationMode.hybrid);
  const [inputKind, setInputKind] = useState<'text' | 'url'>('text');
  const verify = useVerifyClaim();
  const [result, setResult] = useState<VerificationResult | null>(null);
  const [errorMessage, setErrorMessage] = useState('');
  const queryClient = useQueryClient();
  const isValid = input.trim().length >= 8;
  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!isValid) return;
    setErrorMessage('');
    verify.mutate({ data: { input: input.trim(), mode: mode as typeof VerificationMode[keyof typeof VerificationMode] } }, {
      onSuccess: (data) => {
        setResult(data);
        queryClient.invalidateQueries({ queryKey: getListVerificationHistoryQueryKey() });
        window.setTimeout(() => document.getElementById('result-anchor')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60);
      },
      onError: () => setErrorMessage('We could not complete this check. Please try again, or check the API connection above.'),
    });
  };
  return (
    <>
      <section className="hero">
        <div>
          <div className="eyebrow">A research tool for careful readers</div>
          <h1>Pause. Check.<br /><span style={{ color: '#397365' }}>Then decide.</span></h1>
          <p className="lead">Bring a forwarded claim or news link. TruthLens shows what search-grounded sources say, where they disagree, and what remains uncertain.</p>
        </div>
        <aside className="hero-note">A verdict is a summary of evidence found—not a certificate of truth. Read the sources and keep your judgement in the loop.</aside>
      </section>
      <section className="workspace" aria-label="Claim verification">
        <form className="panel form-panel" onSubmit={onSubmit}>
          <div className="mode-row">
            <span className="field-label" style={{ margin: 0 }}>What are you checking?</span>
            <div className="segmented" role="group" aria-label="Input type">
              <button type="button" className={inputKind === 'text' ? 'selected' : ''} onClick={() => setInputKind('text')} aria-pressed={inputKind === 'text'} data-testid="button-input-type-claim"><FileText size={13} style={{ display: 'inline', verticalAlign: '-2px', marginRight: 5 }} />Claim</button>
              <button type="button" className={inputKind === 'url' ? 'selected' : ''} onClick={() => setInputKind('url')} aria-pressed={inputKind === 'url'} data-testid="button-input-type-url"><Link2 size={13} style={{ display: 'inline', verticalAlign: '-2px', marginRight: 5 }} />News URL</button>
            </div>
          </div>
          <label className="field-label" htmlFor="claim-input">{inputKind === 'url' ? 'Paste a news article URL' : 'Paste a claim or forwarded message'}</label>
          <textarea id="claim-input" className="claim-input" value={input} onChange={(event) => setInput(event.target.value)} maxLength={12000} placeholder={inputKind === 'url' ? 'https://example.org/article...' : '“A message says that…”'} required minLength={8} data-testid="input-claim" />
          <div className="input-meta"><span>{input.length.toLocaleString()} / 12,000 characters · minimum 8</span><span>{inputKind === 'url' ? 'URL' : 'TEXT'}</span></div>
          <div className="mode-row" style={{ alignItems: 'start', marginBottom: 19 }}>
            <div>
              <label className="field-label" htmlFor="verification-mode">Verification approach</label>
              <select id="verification-mode" value={mode} onChange={(event) => setMode(event.target.value)} className="name-input" style={{ width: 'auto', minWidth: 245, margin: 0 }} data-testid="select-verification-mode">
                <option value={VerificationMode.hybrid}>API + TF-IDF evidence ranking</option>
                <option value={VerificationMode.api_only}>API-only verdict</option>
              </select>
            </div>
            <span className="mono" style={{ fontSize: 10, color: '#7c8981', maxWidth: 190, lineHeight: 1.5 }}>TF-IDF ranks text similarity. It does not establish source reliability.</span>
          </div>
          {errorMessage && <div className="inline-error" role="alert" data-testid="status-verification-error">{errorMessage}</div>}
          <div className="form-foot">
            <button className="primary-btn" type="submit" disabled={!isValid || verify.isPending} data-testid="button-verify">
              {verify.isPending ? <LoaderCircle size={16} className="spin" /> : <Search size={16} />}
              {verify.isPending ? 'Checking sources…' : 'Check this claim'} <ArrowRight size={15} />
            </button>
            <span style={{ color: '#7e8981', fontSize: 11 }}>No certainty score. Sources stay visible.</span>
          </div>
        </form>
        <aside className="panel method-card">
          <div className="method-icon"><Activity size={18} /></div>
          <h3>Two signals. Kept distinct.</h3>
          <p>Google Search grounding supplies sources and findings. TF-IDF ranks evidence text by similarity to a claim; it is not another search and does not independently verify facts.</p>
          <div className="method-line"><strong>API-only verdict</strong> reflects the grounding assessment alone.</div>
          <div className="method-line"><strong>API + TF-IDF</strong> combines that assessment with a similarity-ranked evidence view.</div>
        </aside>
      </section>
      <div id="result-anchor">{result && <ResultView result={result} />}</div>
      <section className="section-head">
        <div><div className="eyebrow">A small reminder</div><h2>Evidence is a process.</h2></div>
        <Link href="/about" className="text-btn">How this works <ArrowDownRight size={15} /></Link>
      </section>
      <div className="panel" style={{ padding: '20px 23px', display: 'flex', gap: 14, alignItems: 'start', color: '#66736b', fontSize: 13, lineHeight: 1.6 }}>
        <Info size={18} color="#c87955" style={{ flex: '0 0 auto' }} />
        <span>Look beyond the verdict: inspect source context, check publication dates, and compare independent reporting. TruthLens can miss evidence or misunderstand a claim.</span>
      </div>
    </>
  );
}

function HistoryPage() {
  const queryClient = useQueryClient();
  const history = useListVerificationHistory(undefined, { query: { queryKey: getListVerificationHistoryQueryKey() } });
  const remove = useDeleteVerificationHistoryItem();
  const [removeError, setRemoveError] = useState('');
  const deleteItem = (item: VerificationSummary) => {
    if (!window.confirm('Delete this saved verification? This cannot be undone.')) return;
    setRemoveError('');
    remove.mutate({ verificationId: item.id }, {
      onSuccess: () => queryClient.invalidateQueries({ queryKey: getListVerificationHistoryQueryKey() }),
      onError: () => setRemoveError('Could not delete this saved result. Please try again.'),
    });
  };
  return (
    <>
      <div className="page-title">
        <div><div className="eyebrow">Your saved checks</div><h1 style={{ fontSize: 54, marginBottom: 5 }}>History</h1><p>Revisit what you checked and the evidence returned at the time.</p></div>
        <Link href="/" className="primary-btn"><Search size={15} />Start a check</Link>
      </div>
      {removeError && <div className="inline-error" role="alert">{removeError}</div>}
      <section className="panel history-list" aria-label="Verification history">
        {history.isLoading ? Array.from({ length: 4 }, (_, i) => <div key={i} className="skeleton" aria-label="Loading history" />) : null}
        {history.isError && <ErrorState title="History could not load" message="The saved checks service did not respond. Your past results may still be available." retry={() => history.refetch()} />}
        {history.isSuccess && history.data.length === 0 && <EmptyState />}
        {history.isSuccess && history.data.map((item) => (
          <HistoryRow key={item.id} item={item} onDelete={() => deleteItem(item)} deleting={remove.isPending && remove.variables?.verificationId === item.id} />
        ))}
      </section>
    </>
  );
}

function HistoryRow({ item, onDelete, deleting }: { item: VerificationSummary; onDelete: () => void; deleting: boolean }) {
  return (
    <div className="history-row" data-testid={`row-history-${item.id}`}>
      <Link href={`/history/${item.id}`} className="history-open" data-testid={`link-history-item-${item.id}`}>
        <div className="history-text">{item.submittedInput}</div>
        <div className="history-sub"><span>{dateLabel(item.createdAt)}</span><span>{item.inputType}</span><span>{readableMode(item.mode)}</span></div>
      </Link>
      <div className="history-actions">
        <VerdictBadge verdict={item.verdict} />
        <button className="text-btn" aria-label={`Delete verification ${item.id}`} onClick={onDelete} disabled={deleting} data-testid={`button-delete-history-${item.id}`}>
          {deleting ? <LoaderCircle size={15} /> : <Trash2 size={15} />}
        </button>
      </div>
    </div>
  );
}

function EmptyState() {
  return <div className="empty-state"><div className="empty-mark"><BookOpen size={22} /></div><h3>No checks saved yet</h3><p>When you verify a claim, the result is saved here so you can return to the sources and method later.</p><Link href="/" className="primary-btn"><Search size={15} />Check a claim</Link></div>;
}

function ErrorState({ title, message, retry }: { title: string; message: string; retry: () => void }) {
  return <div className="error-state"><div className="empty-mark" style={{ background: '#f4e7e2', color: '#98453e' }}><X size={22} /></div><h3>{title}</h3><p>{message}</p><button type="button" className="secondary-btn" onClick={retry} data-testid="button-retry"><Activity size={15} />Try again</button></div>;
}

function HistoryItemPage() {
  const [, params] = useRoute('/history/:verificationId');
  const id = Number(params?.verificationId);
  const detail = useGetVerificationHistoryItem(id, { query: { enabled: Number.isInteger(id) && id > 0, queryKey: getGetVerificationHistoryItemQueryKey(id) } });
  const queryClient = useQueryClient();
  const remove = useDeleteVerificationHistoryItem();
  const [, navigate] = useLocation();
  const [deleteError, setDeleteError] = useState('');
  if (!Number.isInteger(id) || id <= 0) return <ErrorState title="Invalid saved result" message="The verification ID in this address is not valid." retry={() => navigate('/history')} />;
  const deleteResult = () => {
    if (!window.confirm('Delete this saved verification? This cannot be undone.')) return;
    remove.mutate({ verificationId: id }, {
      onSuccess: () => {
        queryClient.invalidateQueries({ queryKey: getListVerificationHistoryQueryKey() });
        queryClient.removeQueries({ queryKey: getGetVerificationHistoryItemQueryKey(id) });
        navigate('/history');
      },
      onError: () => setDeleteError('Could not delete this result. Please try again.'),
    });
  };
  return (
    <>
      <div className="page-title">
        <div><Link href="/history" className="text-btn" style={{ paddingLeft: 0 }}><ArrowLeft size={15} />Back to history</Link><div className="eyebrow" style={{ marginTop: 12 }}>Saved verification · #{id}</div></div>
        <button className="danger-btn" type="button" onClick={deleteResult} disabled={remove.isPending} data-testid="button-delete-current-result">{remove.isPending ? <LoaderCircle size={15} /> : <Trash2 size={15} />}Delete result</button>
      </div>
      {deleteError && <div className="inline-error" role="alert">{deleteError}</div>}
      {detail.isLoading && <div className="panel"><div className="skeleton" /><div className="skeleton" /></div>}
      {detail.isError && <ErrorState title="Saved result unavailable" message="This result could not be loaded. It may have been removed, or the service may be temporarily unavailable." retry={() => detail.refetch()} />}
      {detail.data && <ResultView result={detail.data} />}
    </>
  );
}

function ResearchPage() {
  const queryClient = useQueryClient();
  const status = useGetResearchStatus({ query: { queryKey: getGetResearchStatusQueryKey() } });
  const evaluate = useEvaluateResearchDataset();
  const [csvContent, setCsvContent] = useState('');
  const [datasetName, setDatasetName] = useState('');
  const [fileError, setFileError] = useState('');
  const [evalError, setEvalError] = useState('');
  const [evaluation, setEvaluation] = useState<ResearchEvaluation | null>(null);
  const [fileLabel, setFileLabel] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);
  const loadFile = (file?: File) => {
    if (!file) return;
    setFileError('');
    if (!file.name.toLowerCase().endsWith('.csv')) {
      setFileError('Choose a CSV file to evaluate.');
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const content = String(reader.result ?? '');
      if (content.length < 8) {
        setFileError('This file appears to be empty or too short to evaluate.');
        return;
      }
      setCsvContent(content);
      setDatasetName(file.name.replace(/\.csv$/i, ''));
      setFileLabel(file.name);
    };
    reader.onerror = () => setFileError('The CSV file could not be read. Try another file.');
    reader.readAsText(file);
  };
  const runEvaluation = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!csvContent.trim() || !datasetName.trim()) return;
    setEvalError('');
    evaluate.mutate({ data: { csvContent, datasetName: datasetName.trim() } }, {
      onSuccess: (data) => {
        setEvaluation(data);
        queryClient.invalidateQueries({ queryKey: getGetResearchStatusQueryKey() });
      },
      onError: () => setEvalError('Evaluation failed. Check the CSV headers and labels, then try again.'),
    });
  };
  const activeEvaluation = evaluation ?? status.data?.latestEvaluation ?? null;
  return (
    <>
      <div className="page-title">
        <div><div className="eyebrow">Evaluation lab</div><h1 style={{ fontSize: 54, marginBottom: 5 }}>Research</h1><p>Compare actual model outputs against a labelled CSV—not a synthetic benchmark.</p></div>
        <span className="mono" style={{ color: '#728078', fontSize: 11 }}>REPRODUCIBLE · LABELLED · REVIEWABLE</span>
      </div>
      {status.isLoading && <div className="panel" style={{ padding: 20 }}><div className="skeleton" /></div>}
      {status.isError && <div className="panel"><ErrorState title="Research status unavailable" message="The evaluation status could not be fetched. You can still prepare a CSV and retry." retry={() => status.refetch()} /></div>}
      {status.data && <div className="status-strip" data-testid="status-dataset">
        <span>{status.data.datasetLoaded ? `Loaded dataset · ${status.data.datasetName ?? 'Unnamed dataset'}` : 'No dataset loaded yet'}</span>
        <span>{status.data.datasetLoaded ? `${status.data.datasetRows.toLocaleString()} rows` : 'Upload a labelled CSV below'}</span>
      </div>}
      <div className="research-layout">
        <form className="panel upload-panel" onSubmit={runEvaluation}>
          <div className="eyebrow">Run an evaluation</div>
          <h3 style={{ margin: '9px 0 17px', font: '500 23px var(--app-font-serif)' }}>Bring labelled data</h3>
          <input ref={(node) => { fileRef.current = node; }} type="file" accept=".csv,text/csv" hidden onChange={(event) => loadFile(event.target.files?.[0])} data-testid="input-research-csv" />
          <div className="dropzone">
            <Upload size={21} />
            <p>Select a labelled CSV from your device.</p>
            <button type="button" className="secondary-btn" onClick={() => fileRef.current?.click()} data-testid="button-choose-csv"><FileSpreadsheet size={15} />Choose CSV</button>
            {fileLabel && <div className="file-name" data-testid="text-selected-dataset">{fileLabel}</div>}
          </div>
          <a
            className="template-link"
            href={`data:text/csv;charset=utf-8,${encodeURIComponent('claim,label\r\n')}`}
            download="truthlens-labelled-claims-template.csv"
          >
            Download header-only CSV template
          </a>
          <label className="field-label" htmlFor="dataset-name" style={{ marginTop: 18 }}>Dataset name</label>
          <input id="dataset-name" className="name-input" value={datasetName} onChange={(event) => setDatasetName(event.target.value)} maxLength={160} placeholder="e.g. Media literacy seminar" required data-testid="input-dataset-name" />
          {fileError && <div className="inline-error" role="alert">{fileError}</div>}
          {evalError && <div className="inline-error" role="alert">{evalError}</div>}
          <button type="submit" className="primary-btn" style={{ width: '100%' }} disabled={!csvContent || !datasetName.trim() || evaluate.isPending} data-testid="button-run-evaluation">
            {evaluate.isPending ? <LoaderCircle size={15} /> : <Microscope size={15} />}{evaluate.isPending ? 'Evaluating predictions…' : 'Evaluate dataset'}
          </button>
          <p style={{ fontSize: 11, lineHeight: 1.55, color: '#7b877f', margin: '14px 0 0' }}>Use claim,label or text,verdict headers. Labels: Supported, Contradicted, Mixed Evidence, Insufficient Evidence. Limit: 25 rows; each row makes a Gemini Search-grounded request and uses API quota.</p>
        </form>
        <section>
          {activeEvaluation ? <EvaluationReport evaluation={activeEvaluation} /> : (
            <div className="panel empty-state" style={{ minHeight: 265, display: 'grid', alignContent: 'center' }}>
              <div className="empty-mark"><Microscope size={22} /></div><h3>No evaluation to show</h3>
              <p>Upload a labelled CSV to compare API-only and API + TF-IDF performance. Results will appear here after evaluation.</p>
              <p className="mono" style={{ fontSize: 10 }}>SUPPORTED LABELS: {verdicts.join(' · ')}</p>
            </div>
          )}
        </section>
      </div>
    </>
  );
}

function MetricSet({ title, metrics }: { title: string; metrics: ResearchEvaluation['apiOnly'] }) {
  const entries = [
    ['Accuracy', metrics.accuracy],
    ['Precision', metrics.precision],
    ['Recall', metrics.recall],
    ['Macro F1', metrics.macroF1],
  ] as const;
  return (
    <div className="comparison">
      <h3>{title}</h3><div className="comparison-caption">Aggregate metrics across the labelled evaluation rows</div>
      <div className="metrics">{entries.map(([label, value]) => <div className="metric" key={label}><span>{label}</span><strong>{(value * 100).toFixed(1)}%</strong></div>)}</div>
    </div>
  );
}

function ConfusionMatrix({ title, labels, matrix }: { title: string; labels: string[]; matrix: number[][] }) {
  return (
    <div className="comparison">
      <h3>{title}</h3>
      <div className="comparison-caption">Rows = actual label · columns = predicted label</div>
      <div className="matrix-wrap"><table className="matrix">
        <thead><tr><th scope="col">Actual ↓ / Predicted →</th>{labels.map((label) => <th scope="col" key={label}>{label}</th>)}</tr></thead>
        <tbody>{labels.map((label, row) => <tr key={label}><th scope="row">{label}</th>{labels.map((_, col) => <td key={col}>{matrix[row]?.[col] ?? '—'}</td>)}</tr>)}</tbody>
      </table></div>
    </div>
  );
}

function EvaluationReport({ evaluation }: { evaluation: ResearchEvaluation }) {
  return (
    <div data-testid={`report-evaluation-${evaluation.id}`}>
      <div className="panel" style={{ padding: 21, marginBottom: 15 }}>
        <div className="eyebrow">Latest evaluation · {dateLabel(evaluation.evaluatedAt)}</div>
        <h2 style={{ fontSize: 28, margin: '9px 0' }}>{evaluation.datasetName}</h2>
        <div className="history-sub"><span>{evaluation.rowCount.toLocaleString()} evaluated rows</span><span>Labels: {evaluation.labels.join(' · ')}</span></div>
      </div>
      <MetricSet title="API-only verdict" metrics={evaluation.apiOnly} />
      <MetricSet title="API + TF-IDF evidence ranking" metrics={evaluation.apiPlusMl} />
      <ConfusionMatrix title="API-only confusion matrix" labels={evaluation.labels} matrix={evaluation.confusionMatrixApiOnly} />
      <ConfusionMatrix title="API + TF-IDF confusion matrix" labels={evaluation.labels} matrix={evaluation.confusionMatrixApiPlusMl} />
      <div className="section-head" style={{ marginTop: 29 }}><div><div className="eyebrow">Row-level comparison</div><h2 style={{ fontSize: 27 }}>Predictions in context</h2></div><span className="mono" style={{ fontSize: 10, color: '#7d8982' }}>{evaluation.rows.length} ROWS RETURNED</span></div>
      <section className="panel research-rows" aria-label="Evaluation rows">
        <div className="evaluation-row header"><span>CLAIM</span><span>ACTUAL</span><span>API-ONLY</span><span>API + TF-IDF</span></div>
        {evaluation.rows.length ? evaluation.rows.map((row, i) => (
          <div className="evaluation-row" key={`${row.claim}-${i}`} data-testid={`row-evaluation-${i}`}>
            <span className="claim-cell">{row.claim}</span><span className="row-label">{row.actualLabel}</span><span><VerdictBadge verdict={row.apiPrediction} /></span><span><VerdictBadge verdict={row.hybridPrediction} /></span>
          </div>
        )) : <div className="empty-state"><p>No row-level details were returned by the evaluation.</p></div>}
      </section>
    </div>
  );
}

function AboutPage() {
  return (
    <>
      <div className="page-title">
        <div><div className="eyebrow">Method & limits</div><h1 style={{ fontSize: 54, marginBottom: 5 }}>A lens, not a gavel.</h1><p>TruthLens helps students inspect suspicious claims without masking the uncertainty.</p></div>
        <div className="method-icon"><Info size={18} /></div>
      </div>
      <div className="panel" style={{ padding: '27px 30px' }}>
        <div className="eyebrow">What happens during a check</div>
        <p style={{ font: '500 25px/1.4 var(--app-font-serif)', maxWidth: 800, margin: '13px 0 0', color: '#354d45' }}>A claim is sent for grounded analysis. Search sources are surfaced alongside explanations, while an optional TF-IDF step ranks evidence by how much its text resembles the claim.</p>
      </div>
      <div className="about-grid">
        <article className="panel about-card"><div className="number">01</div><h3>Grounding sources</h3><p>Google Search grounding results are the external sources attached to an API response. You can open and inspect each source; TruthLens does not guarantee that every relevant source was found.</p></article>
        <article className="panel about-card"><div className="number">02</div><h3>Similarity is not verification</h3><p>TF-IDF compares word-weight patterns in text. A similarity score can help order potentially relevant evidence, but matching words do not mean a source supports a claim—or that the source is trustworthy.</p></article>
        <article className="panel about-card"><div className="number">03</div><h3>Two views, plainly labelled</h3><p>The API-only verdict reflects the grounded API assessment. API + TF-IDF is the hybrid view that incorporates similarity-based evidence ranking. The two are shown separately so their roles are not confused.</p></article>
        <article className="panel about-card"><div className="number">04</div><h3>Verdicts are coarse</h3><p>Each result uses one of four labels: {verdicts.map((v, i) => <span key={v}><strong>{v}</strong>{i < verdicts.length - 1 ? ', ' : '.'}</span>)} These labels summarize a response; they are not calibrated probabilities or proof.</p></article>
        <article className="panel about-card"><div className="number">05</div><h3>Shared prototype history</h3><p>This prototype stores checks in one shared SQLite database and does not separate records by user. Avoid submitting personal or sensitive content on a public deployment.</p></article>
      </div>
      <div className="callout"><strong>Limits worth keeping in view.</strong> Sources may be incomplete, out of date, or misread. Claims can contain multiple assertions and context can change their meaning. Check original reporting, dates, and independent sources before sharing or acting on a result.</div>
      <div className="section-head"><div><div className="eyebrow">A research prototype</div><h2>Designed to show its working.</h2></div><Link href="/" className="text-btn">Try a check <ArrowRight size={15} /></Link></div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(220px,1fr))', gap: 12 }}>
        <div className="panel about-card"><h3>Source first</h3><p>Inspect the evidence instead of relying on a single verdict word.</p></div>
        <div className="panel about-card"><h3>Method visible</h3><p>Keep search grounding and lexical similarity distinct.</p></div>
        <div className="panel about-card"><h3>Uncertainty admitted</h3><p>“Insufficient evidence” is a valid outcome—not a failure to be hidden.</p></div>
      </div>
    </>
  );
}

function RouteContent() {
  return (
    <Switch>
      <Route path="/" component={HomePage} />
      <Route path="/history" component={HistoryPage} />
      <Route path="/history/:verificationId" component={HistoryItemPage} />
      <Route path="/research" component={ResearchPage} />
      <Route path="/about" component={AboutPage} />
      <Route component={NotFound} />
    </Switch>
  );
}

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ErrorBoundary>
        <Shell><RouteContent /></Shell>
      </ErrorBoundary>
    </QueryClientProvider>
  );
}

export default App;
