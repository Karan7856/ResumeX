import { actionLabels, MAX_WEEKS, preparationReason } from './preparationSchedule.js'
import { evidenceCategory } from './universityEvidence.js'
import { statusLabel } from './skillRoadmap.js'
import { preparationForProfile } from './preparationPlans.js'
import { preferenceLabels, preferenceResourceLabel, preferenceSourceLabel, roadmapLabels } from './learningPreferences.js'

const color = {
  ink: '#172538', muted: '#43546A', navy: '#18355B', teal: '#087069',
  line: '#CCD8E3', tint: '#EFF6FA', alternate: '#F6F9FB', amber: '#7A440E', warning: '#FFF4DC',
}

const title = text => ({ text, style: 'section' })
const sectionIntro = (heading, ...body) => ({ stack: [title(heading), ...body], unbreakable: true })
const muted = text => ({ text, style: 'muted' })
const normal = text => ({ text, margin: [0, 0, 0, 5] })

function link([text, url]) {
  return /^https:\/\//i.test(url)
    ? { text, link: url, color: color.teal, decoration: 'underline', fontSize: 9 }
    : muted(text)
}

const grid = {
  vLineWidth: () => 0,
  hLineWidth: (index, node) => index === 0 || index === node.table.body.length ? 0 : 0.5,
  hLineColor: () => color.line,
  fillColor: index => index === 0 ? color.tint : index % 2 === 0 ? color.alternate : '#FFFFFF',
  paddingLeft: () => 8, paddingRight: () => 8, paddingTop: () => 5, paddingBottom: () => 5,
}

function table(widths, headers, rows, heading) {
  const numericHeaders = new Set(['Total time', 'Beyond week 16', 'Hours'])
  const headingRow = heading ? [[{ ...title(heading), colSpan: widths.length, fillColor: '#FFFFFF' },
    ...widths.slice(1).map(() => ({}))]] : []
  return {
    table: { widths, headerRows: heading ? 2 : 1, keepWithHeaderRows: 1, dontBreakRows: true,
      body: [...headingRow, headers.map(text => ({
        text, style: 'columnLabel', alignment: numericHeaders.has(text) ? 'right' : 'left',
      })), ...rows] },
    layout: heading ? { ...grid, fillColor: index => index === 0 ? '#FFFFFF' : grid.fillColor(index - 1) } : grid,
    margin: [0, 0, 0, 8],
  }
}

const hoursCell = hours => ({ text: hours + ' h', alignment: 'right', bold: true, color: color.navy })

function panel(stack, fill) {
  return {
    table: { widths: ['*'], dontBreakRows: true, body: [[{ stack, fillColor: fill }]] },
    layout: { hLineWidth: () => 0, vLineWidth: () => 0, paddingLeft: () => 10,
      paddingRight: () => 10, paddingTop: () => 8, paddingBottom: () => 8 },
    margin: [0, 0, 0, 8],
  }
}

function overview(profile, plan, selection) {
  return [
    { text: 'RESUMEX   /   PLACEMENT PREPARATION', style: 'eyebrow' },
    { text: profile.label, style: 'role' },
    ...(plan.version ? [normal(roadmapLabels[plan.version])] : []),
    { canvas: [{ type: 'line', x1: 0, y1: 0, x2: 507, y2: 0, lineWidth: 1, lineColor: color.teal }] },
    {
      table: { widths: ['*', '*', '*'], dontBreakRows: true, body: [[
        { stack: [{ text: plan.required + ' h', style: 'metric' }, muted(plan.required + ' hours required')] },
        { stack: [{ text: plan.estimatedWeeks + ' weeks', style: 'metric' }, muted('Estimated preparation')] },
        { stack: [{ text: plan.weeklyHours + ' h/week', style: 'metric' }, muted('Your study pace')] },
      ]] },
      layout: {
        hLineWidth: () => 0, vLineWidth: i => i === 0 || i === 3 ? 0 : 1,
        vLineColor: () => '#FFFFFF', fillColor: () => color.tint,
        paddingLeft: () => 10, paddingRight: () => 10, paddingTop: () => 9, paddingBottom: () => 9,
      },
      margin: [0, 11, 0, 8],
    },
    normal(`${plan.scheduled} hours scheduled within the ${MAX_WEEKS}-week window. Study capacity at this pace is ${plan.weeklyHours * MAX_WEEKS} hours.`),
    ...(plan.optionalHours > 0 ? [normal(`${plan.optionalHours} optional hours outside the compulsory schedule.`)] : []),
    ...(selection.tools.length ? [normal('Practice stack · ' + selection.tools.join(', '))] : []),
    ...(selection.reason ? [muted(selection.reason)] : []),
    ...(selection.required.length ? [normal('Mandatory technologies · ' + selection.required.join(', '))] : []),
    ...(plan.shortfall ? [panel([
      { text: 'Time shortfall', bold: true, color: color.amber },
      { text: plan.shortfall + ' hours remain beyond week ' + MAX_WEEKS + '. See deferred work below.', color: color.amber },
    ], color.warning)] : []),
  ]
}

export function preparationDocument(profile, plan, config = preparationForProfile(profile)) {
  const { exclusions, industry, verifiedOn, portfolio, interview, selection } = config
  const deferred = [
    ...exclusions,
    ...plan.competencies.filter(topic => topic.action === 'skip' && !topic.optionalRevision)
      .map(topic => topic.title + (topic.preference ? ' · Self-reported knowledge. Optional reference only.' : ' · Student confirmed completion check.')),
    ...plan.deferred.map(task => task.title + ' · ' + task.hours + ' hours beyond the 16-week window.'),
  ]
  const campus = (profile.campus_skills ?? []).flatMap(skill => skill.evidence.map(item => [
    { stack: [
      { text: [skill.label, item.company, item.title].filter(Boolean).join(' · '), bold: true },
      muted([evidenceCategory(item), item.drive_code || item.filename].filter(Boolean).join(' · ')),
      { text: item.quote, italics: true, margin: [0, 3, 0, 0] },
    ] },
  ]))
  const contextual = plan.competencies.some(topic => topic.contextual)
  const evidenceIds = new Map()
  function resumeEvidence(snippet) {
    if (!snippet) return []
    const text = snippet.trim().replace(/\s+/g, ' ')
    if (evidenceIds.has(text)) return [muted('Résumé evidence · see ' + evidenceIds.get(text))]
    const id = 'R' + (evidenceIds.size + 1)
    evidenceIds.set(text, id)
    return [muted(`Résumé evidence [${id}] · ${text}`)]
  }
  const projectEvidence = resumeEvidence(plan.project?.evidence)
  const assignments = plan.version ? plan.groups.flatMap(group => group.tasks.filter(task => task.action === 'project')) : []
  const repeatsAssignment = text => assignments.some(task => task.check === text)
  const portfolioSummary = [
    ...(plan.project ? [
      { text: 'Reuse your existing project', bold: true, color: color.navy },
      ...(plan.project.title ? [normal(plan.project.title)] : []),
      ...projectEvidence,
    ] : repeatsAssignment(portfolio) ? [] : [
      { text: 'Portfolio project', bold: true, color: color.navy }, normal(portfolio),
    ]),
    ...(repeatsAssignment(interview) ? [] : [{ text: 'Interview preparation', bold: true, color: color.navy }, { text: interview }]),
  ]
  const portfolioBlocks = [
    ...(portfolioSummary.length ? [panel(portfolioSummary, color.tint)] : []),
    ...assignments.map(task => ({
      stack: [{ text: task.title + ' · ' + task.hours + ' h', bold: true }, normal(task.check)], unbreakable: true,
    })),
  ]
  const syllabus = plan.competencies.map(topic => [
    { stack: [
      { text: topic.title, bold: true },
      muted('Résumé status: ' + statusLabel[topic.status] + ' · ' + topic.basis),
      { text: preparationReason(topic), margin: [0, 3, 0, 0] },
      ...[...new Set([
        topic.preference || !(topic.contextual && topic.diagnostic) ? topic.evidence : null,
        topic.diagnostic && !topic.preference ? topic.diagnostic.evidence : null,
      ])].flatMap(resumeEvidence),
      ...(topic.diagnostic && !topic.preference ? [muted(topic.diagnostic.reason)] : []),
      ...(topic.preference ? [muted(preferenceSourceLabel(topic))] : []),
      ...(topic.prerequisiteWarning ? [muted(topic.prerequisiteWarning)] : []),
      ...(plan.completedTopics?.includes(topic.id) ? [muted('Student marked this topic complete.')] : []),
      ...(contextual || topic.preference ? [normal(topic.check)] : []),
      ...(topic.resource ? [link(topic.preference ? [`${preferenceResourceLabel(topic)} · ${topic.resource[0]}`, topic.resource[1]] : topic.resource)] : []),
    ] },
    muted(topic.optionalRevision ? 'Optional revision' : topic.preference ? preferenceLabels[topic.preference] : actionLabels[topic.action]),
    hoursCell(topic.hours),
  ])

  return {
    info: { title: 'ResumeX - ' + profile.label + (plan.version ? ' - ' + roadmapLabels[plan.version] : ' roadmap'), author: 'ResumeX' },
    pageSize: 'A4',
    pageMargins: [44, 46, 44, 44],
    defaultStyle: { fontSize: 10, lineHeight: 1.18, color: color.ink },
    styles: {
      eyebrow: { bold: true, fontSize: 9, color: color.teal, characterSpacing: 1.05, margin: [0, 0, 0, 6] },
      role: { bold: true, fontSize: 25, color: color.navy, margin: [0, 0, 0, 9] },
      section: { bold: true, fontSize: 15, color: color.navy, margin: [0, 13, 0, 6] },
      columnLabel: { bold: true, color: color.navy, fontSize: 9 },
      metric: { bold: true, color: color.navy, fontSize: 18 },
      muted: { color: color.muted, fontSize: 9 },
    },
    header: page => page > 1 ? {
      text: 'RESUMEX  /  ' + profile.label, fontSize: 9, color: color.teal,
      bold: true, margin: [44, 19, 44, 0],
    } : null,
    footer: (page, pages) => ({
      columns: [muted('ResumeX  ·  ' + (plan.version ? roadmapLabels[plan.version] : 'Personalized roadmap')), {
        ...muted(page + ' / ' + pages), alignment: 'right',
      }],
      margin: [44, 12, 44, 0],
    }),
    content: [
      ...overview(profile, plan, selection),
      table(['*', 66, 105], ['Module', 'Total time', 'Beyond week 16'], plan.groups.map(group => [
        { text: group.title, bold: true },
        hoursCell(group.hours),
        { text: group.deferred ? group.deferred + ' h' : '—', alignment: 'right',
          color: group.deferred ? color.amber : color.muted },
      ]), 'Roadmap modules'),
      sectionIntro('Portfolio and interview preparation', portfolioBlocks[0]),
      ...portfolioBlocks.slice(1),
      ...plan.weeks.map(week => table(['*', 66], ['Week ' + week.number + ' · ' + week.hours + ' h', 'Hours'], week.tasks.map(task => [
        { stack: [
          { text: task.title, bold: true },
          muted(task.phase + ' · ' + actionLabels[task.action]),
          { text: task.finish ? 'Completion check: ' + task.check
            : contextual && week.number === MAX_WEEKS ? 'Remaining work is listed after week 16.' : 'Continues in the next scheduled block.',
          margin: [0, 3, 0, 0] },
        ] },
        hoursCell(task.hours),
      ]), week.number === 1 ? 'Weekly schedule and completion checks' : null)),
      sectionIntro('Essential syllabus and evidence', normal(plan.optional ? 'Demonstrated work stays visible with optional revision. Essential gaps and focused practice are scheduled.' : plan.version === 'detailed'
        ? 'Learning preferences set the study depth. Résumé evidence and self-reported knowledge are shown separately.'
        : 'Demonstrated skills get a short check. Related experience gets a focused diagnostic, and mentions get targeted practice.'),
      ...(plan.completedTopics ? [muted(`${plan.completedTopics.length} topics marked complete by the student. Preparation estimates are unchanged.`)] : [])),
      table(['*', 95, 46], ['Topic and evidence', 'Learning action', 'Hours'], syllabus),
      ...(plan.optional ?? []).map((item, index) => {
        const body = [normal(`${item.title} · ${item.hours} h`), muted(item.check ?? item.topics.join(', ')),
          ...(item.resource ? [link(item.resource)] : [])]
        return index === 0 ? sectionIntro('Optional improvements', ...body) : { stack: body, unbreakable: true }
      }),
      sectionIntro('Omitted or deferred work', deferred.length ? { ul: deferred.slice(0, 1) } : normal('No work omitted or deferred.')),
      ...(deferred.length > 1 ? [{ ul: deferred.slice(1), margin: [0, 0, 0, 5] }] : []),
      campus.length ? table(['*'], ['Role-specific university notice excerpts'], campus, 'University placement evidence')
        : sectionIntro('University placement evidence', normal('This profile supplied no university excerpts.')),
      sectionIntro('Industry and learning references',
        normal(verifiedOn ? 'Research verified ' + verifiedOn + '.' : 'References from the existing role profile.'),
        muted('Technical documentation supports practice. Employer requirements are shown in the university excerpts when specified.')),
      ...industry.map(([label, url, detail], index) => ({
        stack: [link([label, url]), muted(detail)],
        margin: [0, 0, 0, index < industry.length - 1 ? 5 : 0],
      })),
    ],
  }
}

export async function downloadPreparation(profile, plan, config, signal) {
  const [{ default: pdfMake }, { default: fonts }] = await Promise.all([
    import('pdfmake/build/pdfmake.js'),
    import('pdfmake/build/vfs_fonts.js'),
  ])
  if (signal?.aborted) return
  pdfMake.addVirtualFileSystem(fonts)
  const pdf = pdfMake.createPdf(preparationDocument(profile, plan, config))
  const slug = profile.label.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')
  const version = plan.version === 'detailed' ? '-detailed-personalized' : plan.version === 'normal' ? '-normal' : ''
  const blob = await new Promise(resolve => pdf.getBlob(resolve))
  if (signal?.aborted) return
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'resumex-' + slug + version + '-roadmap.pdf'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
