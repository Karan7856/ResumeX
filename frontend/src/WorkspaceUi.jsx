import { useRef, useState } from 'react'
import { FileText, UploadCloud, X } from 'lucide-react'

export function UploadField({ file, onFile, disabled = false }) {
  const [dragging, setDragging] = useState(false)
  const input = useRef(null)
  return <div className="upload-field">
    <label className={`dropzone${file ? ' has-file' : ''}${dragging ? ' dragging' : ''}`}
      onDragOver={event => { event.preventDefault(); if (!disabled) setDragging(true) }}
      onDragLeave={() => setDragging(false)}
      onDrop={event => { event.preventDefault(); setDragging(false); if (!disabled) onFile(event.dataTransfer.files[0]) }}>
      <input ref={input} aria-label="Upload résumé" type="file" accept=".pdf,.docx" disabled={disabled}
        onChange={event => { onFile(event.target.files[0]); event.target.value = '' }}/>
      <span className="upload-icon">{file ? <FileText size={22}/> : <UploadCloud size={22}/>}</span>
      <b>{file ? file.name : 'Click to upload or drag and drop'}</b>
      <span>{file ? `${(file.size / 1024 / 1024).toFixed(2)} MB · Ready to analyze` : 'PDF or DOCX · Up to 10 MB'}</span>
    </label>
    {file && <div className="upload-actions">
      <button type="button" className="ghost" disabled={disabled} onClick={() => input.current.click()}>Replace résumé</button>
      <button type="button" className="ghost" disabled={disabled} onClick={() => onFile(null)}><X size={14}/> Remove résumé</button>
    </div>}
  </div>
}

export function StatusBadge({ tone = 'neutral', icon: Icon, children }) {
  return <span className={`status-label status-${tone}`}>{Icon && <Icon size={14} aria-hidden="true"/>}{children}</span>
}
