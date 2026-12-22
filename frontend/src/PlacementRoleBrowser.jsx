import { useEffect, useRef, useState } from 'react'
import { BriefcaseBusiness, IndianRupee, Search } from 'lucide-react'
import { usePlacementData } from './PlacementPicker.jsx'

const PAGE_SIZE = 24
const PACKAGE_PRESETS = [
  ['Any', ''],
  ['5+ LPA', '5'],
  ['8+ LPA', '8'],
  ['10+ LPA', '10'],
  ['15+ LPA', '15'],
  ['20+ LPA', '20'],
]

function formatPackage(item) {
  if (item.package_status === 'parsed_lpa' && item.max_lpa != null) {
    return item.min_lpa === item.max_lpa ? `${item.max_lpa} LPA` : `${item.min_lpa}–${item.max_lpa} LPA`
  }
  if (item.package_status === 'stipend_only' && item.stipend_monthly_inr != null) {
    return `₹${Math.round(item.stipend_monthly_inr).toLocaleString('en-IN')}/mo`
  }
  return 'See notice'
}

function PlacementPackageExplorer({ api }) {
  const [minLpa, setMinLpa] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [debouncedRole, setDebouncedRole] = useState('')
  const [companyFilter, setCompanyFilter] = useState('')
  const [debouncedCompany, setDebouncedCompany] = useState('')
  const [sortBy, setSortBy] = useState('highest')
  const [showAll, setShowAll] = useState(false)
  const [state, setState] = useState({ loading: true, data: null, error: '' })

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedRole(roleFilter.trim()), 240)
    return () => window.clearTimeout(timer)
  }, [roleFilter])

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedCompany(companyFilter.trim()), 240)
    return () => window.clearTimeout(timer)
  }, [companyFilter])

  useEffect(() => {
    const controller = new AbortController()
    const params = new URLSearchParams()
    params.set('limit', showAll ? '50' : '12')
    params.set('sort_by', sortBy)
    const parsedMin = Number(minLpa)
    if (minLpa.trim() !== '' && Number.isFinite(parsedMin) && parsedMin >= 0) {
      params.set('min_lpa', String(parsedMin))
    }
    if (debouncedRole) params.set('role', debouncedRole)
    if (debouncedCompany) params.set('company', debouncedCompany)

    setState(prev => ({ ...prev, loading: true, error: '' }))
    fetch(`${api}/api/placement/stats?${params.toString()}`, { signal: controller.signal })
      .then(async response => {
        if (!response.ok) {
          throw new Error(response.status === 503 ? 'Placement package data is unavailable in this workspace.' : 'Could not load package stats.')
        }
        return response.json()
      })
      .then(data => {
        if (!controller.signal.aborted) setState({ loading: false, data, error: '' })
      })
      .catch(err => {
        if (!controller.signal.aborted) {
          setState({ loading: false, data: null, error: err.message || 'Could not load package stats.' })
        }
      })
    return () => controller.abort()
  }, [api, minLpa, debouncedRole, debouncedCompany, sortBy, showAll])

  const data = state.data
  const summary = data?.package_summary

  return (
    <section className="card package-explorer" aria-label="Package and role explorer">
      <div className="package-head">
        <div className="panel-heading">
          <span className="section-icon"><IndianRupee size={18} aria-hidden="true" /></span>
          <div>
            <h2>Package &amp; role explorer</h2>
            <p className="muted small">Filter campus drives by minimum CTC (LPA), role, and company — or ask Copilot in plain English.</p>
          </div>
        </div>
        {data?.corpus_totals && (
          <span className="package-corpus-pill">
            {data.corpus_totals.unique_companies} companies · {data.corpus_totals.total_notices} drives
          </span>
        )}
      </div>

      <div className="package-filters">
        <div className="package-presets" role="group" aria-label="Minimum package presets">
          {PACKAGE_PRESETS.map(([label, value]) => (
            <button
              key={label}
              type="button"
              className={`ghost package-chip${minLpa === value ? ' is-active' : ''}`}
              aria-pressed={minLpa === value}
              onClick={() => { setMinLpa(value); setShowAll(false) }}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="package-inputs">
          <label className="field">
            Min LPA
            <input
              type="number"
              min="0"
              max="200"
              step="0.5"
              value={minLpa}
              placeholder="e.g. 10"
              onChange={e => { setMinLpa(e.target.value); setShowAll(false) }}
            />
          </label>
          <label className="field">
            Role filter
            <input
              type="search"
              value={roleFilter}
              placeholder="e.g. SDE, Data Analyst, AI/ML"
              onChange={e => { setRoleFilter(e.target.value); setShowAll(false) }}
            />
          </label>
          <label className="field">
            Company
            <input
              type="search"
              value={companyFilter}
              placeholder="e.g. TCS, Amazon, Cognizant"
              onChange={e => { setCompanyFilter(e.target.value); setShowAll(false) }}
            />
          </label>
          <label className="field">
            Sort
            <select value={sortBy} onChange={e => setSortBy(e.target.value)}>
              <option value="highest">Highest CTC</option>
              <option value="lowest">Lowest CTC</option>
            </select>
          </label>
        </div>
      </div>

      {state.error && <p className="alert" role="alert">{state.error}</p>}

      {data && (
        <>
          <dl className="roadmap-metrics package-kpis">
            <div>
              <dt>Unique companies</dt>
              <dd>{data.unique_companies_count}</dd>
            </div>
            <div>
              <dt>Matching drives</dt>
              <dd>{data.matching_notices_count}</dd>
            </div>
            <div>
              <dt>Highest CTC</dt>
              <dd>{summary?.highest_lpa != null ? `${summary.highest_lpa} LPA` : '—'}</dd>
            </div>
            <div>
              <dt>Median CTC</dt>
              <dd>{summary?.median_lpa != null ? `${summary.median_lpa} LPA` : '—'}</dd>
            </div>
          </dl>

          {summary && (
            <p className="muted small package-note">
              {summary.parsed_count} drive(s) include a parsed annual LPA
              {summary.without_lpa_count > 0 ? ` · ${summary.without_lpa_count} stipend-only or unparsed` : ''}
              {data.corpus_totals ? ` · ${data.corpus_totals.unique_companies} unique companies across ${data.corpus_totals.total_notices} total notices.` : ''}
            </p>
          )}

          {data.companies?.length > 0 ? (
            <>
              <div className="copilot-table-wrap package-table-wrap">
                <table className="copilot-table">
                  <thead>
                    <tr>
                      <th>Company</th>
                      <th>Package</th>
                      <th>Role(s)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.companies.map((row, idx) => (
                      <tr key={`${row.company}-${idx}`}>
                        <td><strong>{row.company}</strong></td>
                        <td className="package-val">{formatPackage(row)}</td>
                        <td>{row.titles?.length ? row.titles.join(' · ') : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {data.matching_notices_count > 12 && (
                <div className="package-more">
                  <button type="button" className="ghost" onClick={() => setShowAll(v => !v)}>
                    {showAll ? 'Show top 12' : `Show up to 50 (${data.matching_notices_count} total)`}
                  </button>
                </div>
              )}
            </>
          ) : (
            <p className="muted small">No campus drives match these filters. Try lowering the minimum LPA or clearing the role or company filter.</p>
          )}
        </>
      )}
    </section>
  )
}

export default function PlacementRoleBrowser({ api }) {
  const [query, setQuery] = useState('')
  const [limit, setLimit] = useState(PAGE_SIZE)
  const [roleId, setRoleId] = useState('')
  const [familyId, setFamilyId] = useState('')
  const [specialtyId, setSpecialtyId] = useState('')
  const detailsPanel = useRef(null)
  const { data, error, retry } = usePlacementData(api, '/api/placement/discovered-roles')
  const detail = usePlacementData(api, roleId && `/api/placement/discovered-roles/${roleId}`)
  const family = data?.top_families?.find(item => item.id === familyId)
  const specialty = family?.specialties?.find(item => item.id === specialtyId)
  const roleScope = specialty ?? family
  const familyRoles = new Set(roleScope?.role_ids)
  const terms = query.trim().toLowerCase().split(/\s+/)
  const matches = data?.roles.filter(role => {
    const searchable = [role.label, ...role.companies].join(' ').toLowerCase()
    return (!family || familyRoles.has(role.id)) && terms.every(term => searchable.includes(term))
  }) ?? []

  useEffect(() => {
    if (roleId) detailsPanel.current?.focus()
  }, [roleId])

  function selectFamily(id) {
    setFamilyId(id)
    selectSpecialty('')
    setQuery('')
  }

  function selectSpecialty(id) {
    setSpecialtyId(id)
    setRoleId('')
    setLimit(PAGE_SIZE)
  }

  return <main className="layout placement-layout insights-layout">
    <header className="match-intro workspace-intro"><span className="hero-eyebrow">Campus Hiring Signals · Verified Evidence</span><h1>Placement insights</h1><p>Explore job titles, companies, and skills from available university notices.</p></header>
    <PlacementPackageExplorer api={api} />
    <section className="card input-card">
      <div className="panel-heading"><span className="section-icon"><BriefcaseBusiness size={19}/></span><h2>Browse placement roles</h2></div>
      <label className="field">Search job titles or companies
        <span className="search-field"><Search size={16} aria-hidden="true"/><input type="search" value={query} placeholder="e.g. sales, engineer, marketing"
          onChange={event => { setQuery(event.target.value); setLimit(PAGE_SIZE) }} /></span>
      </label>
      {!!data?.top_families?.length && <details className="match-sources">
        <summary>Browse the top 10 role families</summary>
        <p className="muted">Ranked by campus notice volume and October 2026 Indian hiring signals.</p>
        <div className="target-role-grid" role="group" aria-label="Filter by role family">
          {data.top_families.map(item => <button type="button" key={item.id} className="ghost target-role"
            aria-pressed={familyId === item.id} onClick={() => selectFamily(item.id)}>
            <strong>{item.label}</strong>
            <span>{item.notice_count} {item.notice_count === 1 ? 'notice' : 'notices'}</span>
          </button>)}
        </div>
        <details>
          <summary>How the ranking was built</summary>
          <p className="muted">Each notice counts once per family. A notice can appear in several families if it lists different types of work.</p>
          <p><a href="https://www.infoedge.in/pdfs/News_Events_pdfs/Naukri-Jobspeak-October-2026.pdf">Naukri JobSpeak</a>
            {' · '}<a href="https://peoplelogic.in/report/state-of-hiring-report-october-2026/">PeopleLogic State of Hiring</a></p>
        </details>
      </details>}
      {family && <div>
        <h2>{family.label}</h2>
        <button type="button" className="ghost" onClick={() => selectFamily('')}>Show all role families</button>
        {family.specialties?.length > 0 && <div className="target-role-grid" role="group" aria-label="Filter by data specialty">
          <button type="button" className="ghost target-role" aria-pressed={!specialtyId}
            onClick={() => selectSpecialty('')}>All data roles</button>
          {family.specialties.map(item => <button type="button" key={item.id} className="ghost target-role"
            aria-pressed={specialtyId === item.id} onClick={() => selectSpecialty(item.id)}>
            <strong>{item.label}</strong>
            <span>{item.role_ids.length} titles</span>
          </button>)}
        </div>}
      </div>}
      {error && <div className="alert" role="alert"><p>{error}</p><button type="button" className="ghost" onClick={retry}>Try again</button></div>}
      {!data && !error && <p role="status">Scanning local placement notices…</p>}
      {data && <p className="muted" role="status">
        {matches.length} of {roleScope ? roleScope.role_ids.length : data.roles.length} titles · {data.files_scanned} {data.is_snapshot ? 'campus notices indexed' : 'HTML files scanned'}
      </p>}
      {data && matches.length === 0 && <p>{data.files_scanned ? 'No matching job titles or companies.' : 'University notices are unavailable in this workspace.'}</p>}
      <div className="target-role-grid">
        {matches.slice(0, limit).map(role => <button type="button" key={role.id}
          className="ghost target-role" aria-pressed={roleId === role.id}
          onClick={() => setRoleId(role.id)}>
          <strong>{role.label}</strong>
          <span>{role.notice_count} {role.notice_count === 1 ? 'notice' : 'notices'}</span>
        </button>)}
      </div>
      {matches.length > limit && <button type="button" className="ghost"
        onClick={() => setLimit(current => current + PAGE_SIZE)}>Show more roles</button>}
    </section>
    {roleId ? <section className="results card" aria-label="Placement role details" aria-live="polite" tabIndex={-1} ref={detailsPanel}>
      {detail.error && <div><p className="alert" role="alert">{detail.error}</p><button type="button" className="ghost" onClick={detail.retry}>Try again</button></div>}
      {!detail.error && !detail.data && <p role="status">Loading source notices…</p>}
      {detail.data && <RoleNotices role={detail.data} />}
    </section> : <section className="card empty"><h2>Explore a role</h2><p className="muted">Select a job title to see its source notices and employer requirements.</p></section>}
  </main>
}

function RoleNotices({ role }) {
  return <>
    <h2>{role.label}</h2>
    {role.sources.map((source, index) => <details key={`${source.company || 'notice'}-${source.filename || index}`} open={role.sources.length === 1}>
      <summary>{source.company || 'Placement notice'} {source.drive_code && `· ${source.drive_code}`}</summary>
      {source.filename && <p className="muted small">{source.filename}</p>}
      {source.skills.length > 0 && <>
        <h3>Skills listed by the employer</h3>
        <ul>{source.skills.map((skill, index) => <li key={index}>{skill}</li>)}</ul>
      </>}
      {source.profile && <>
        <h3>Job profile</h3>
        <p className="jd-profile">{source.profile}</p>
      </>}
      {!source.skills.length && !source.profile && <p>This notice lists the title without a separate profile for it.</p>}
    </details>)}
  </>
}
