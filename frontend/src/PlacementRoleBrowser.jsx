import { useEffect, useRef, useState } from 'react'
import { BriefcaseBusiness, Search } from 'lucide-react'
import { usePlacementData } from './PlacementPicker.jsx'

const PAGE_SIZE = 24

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
    <header className="match-intro workspace-intro"><h1>Placement insights</h1><p>Explore job titles, companies, and skills from available university notices.</p></header>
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
        {matches.length} of {roleScope ? roleScope.role_ids.length : data.roles.length} titles · {data.files_scanned} HTML files scanned
      </p>}
      {data && matches.length === 0 && <p>{data.files_scanned ? 'No matching job titles or companies.' : 'University placement notices are unavailable in the public edition.'}</p>}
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
    {role.sources.map(source => <details key={source.filename} open={role.sources.length === 1}>
      <summary>{source.company || 'Placement notice'} {source.drive_code && `· ${source.drive_code}`}</summary>
      <p className="muted small">{source.filename}</p>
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
