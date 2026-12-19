import { useState, type ChangeEvent, type FormEvent } from 'react'
import type { Session } from './api'
import DetailList from './DetailList'
import { requestAccountProfile, type AccountProfile, type CollectionProfile, type ShelterProfile, type VolunteerProfile } from './profileCache'

type Field<T> = { key: Extract<keyof T, string>; label: string; max: number; required?: boolean; type?: 'tel' | 'textarea'; autoComplete?: string }

const personalFields: Field<VolunteerProfile>[] = [
  { key: 'name', label: 'Name', max: 100, required: true, autoComplete: 'name' },
  { key: 'phone', label: 'Phone number', type: 'tel', max: 40, autoComplete: 'tel' },
  { key: 'description', label: 'Description', type: 'textarea', max: 1000 },
]

const shelterFields: Field<ShelterProfile>[] = [
  { key: 'shelterName', label: 'Shelter name', max: 100, required: true, autoComplete: 'organization' },
  { key: 'location', label: 'Shelter address', max: 250, required: true, autoComplete: 'street-address' },
  { key: 'phone', label: 'Shelter phone number', type: 'tel', max: 40, autoComplete: 'tel' },
  { key: 'description', label: 'Shelter description', type: 'textarea', max: 1000 },
]

const collectionFields: Field<CollectionProfile>[] = [
  { key: 'storeName', label: 'Collection store name', max: 100, required: true, autoComplete: 'organization' },
  { key: 'coordinatorName', label: 'Coordinator name', max: 100, required: true, autoComplete: 'name' },
  { key: 'location', label: 'Store address', max: 250, required: true, autoComplete: 'street-address' },
  { key: 'phone', label: 'Phone number', type: 'tel', max: 40, autoComplete: 'tel' },
  { key: 'description', label: 'Description', type: 'textarea', max: 1000 },
]

type ProfileFormProps = {
  session: Session
  details: AccountProfile | null
  loading: boolean
  error: string
  onSaved: (details: AccountProfile) => void
}

export function ProfileForm({ details, ...props }: ProfileFormProps) {
  if (!details) return props.error ? <p role="alert">{props.error}</p> : <p role="status">Loading details…</p>

  return (
    <>
      <div className="dash-facts">
        <DetailList items={[
          { label: 'Email', value: props.session.email },
          ...('collectionId' in details ? [{ label: 'Collection ID', value: <code className="collection-id">{details.collectionId}</code> }] : []),
        ]} />
      </div>
      {'collectionId' in details
        ? <DetailsForm {...props} details={details} fields={collectionFields} />
        : 'shelterName' in details
          ? <DetailsForm {...props} details={details} fields={shelterFields} />
          : <DetailsForm {...props} details={details} fields={personalFields} />}
    </>
  )
}

function DetailsForm<T extends AccountProfile>({ session, details, loading, error, onSaved, fields }: Omit<ProfileFormProps, 'details'> & {
  details: T
  fields: Field<T>[]
}) {
  const [draft, setDraft] = useState<T | null>(null)
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const values = draft ?? details

  function updateField(field: keyof T, value: string) {
    setDraft((current) => ({ ...(current ?? details), [field]: value }))
    setStatus('')
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || loading) return
    setBusy(true)
    try {
      const payload = Object.fromEntries(fields.map(({ key }) => [key, values[key]]))
      const saved = await requestAccountProfile(session, { method: 'PUT', body: JSON.stringify(payload) })
      onSaved(saved)
      setDraft(null)
      setStatus('Details saved.')
    } catch (failure) {
      setStatus(failure instanceof Error ? failure.message : 'The details could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={handleSubmit}>
      {loading && <p role="status">Refreshing details…</p>}
      {error && <p role="alert">{error}</p>}
      {fields.map(({ key, label, type, max, required, autoComplete }) => {
        const props = {
          name: key,
          value: String(values[key]),
          maxLength: max,
          required,
          disabled: busy || loading,
          onChange: (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => updateField(key, event.target.value),
        }
        return (
          <label key={key}>
            {label}
            {type === 'textarea' ? <textarea {...props} rows={5} /> : <input {...props} type={type} autoComplete={autoComplete} />}
          </label>
        )
      })}
      <button className="button primary" type="submit" disabled={busy || loading}>Save details</button>
      <div className="form-status" role="status">{status}</div>
    </form>
  )
}
