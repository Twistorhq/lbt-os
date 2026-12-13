// Prepared by Twistor Holdings LLC.
import { describe, expect, it, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

const classify = vi.fn(() => Promise.resolve({ data: {
  lane: 'licensed', credentials_required: ['denver-hvac-residential'],
  tasks: [{ task: 'hvac-residential-system', lane: 'licensed', credential_required: 'denver-hvac-residential', reasons: [] }],
} }))
vi.mock('../../lib/api', () => ({
  complianceApi: {
    rules: () => Promise.resolve({ data: { version: '1.2.0-angela-2026-12-11', task_rules: [{ task: 'hvac-residential-system' }, { task: 'painting-decoration' }] } }),
    classify: (...a) => classify(...a),
    audit: () => Promise.resolve({ data: [{ audit_id: 'a1', recorded_at: '2026-12-13T16:00:00Z', job: { job_id: 'job-7' }, classification: { lane: 'licensed' }, rule_table_version: '1.2.0', decisions: [{ provider_id: 'shop-1', decision: 'needs_verification', verification_summary: ['insurance unverified'] }] }] }),
  },
}))

import Compliance, { buildJob, taskLabel } from '../Compliance'

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><Compliance /></QueryClientProvider>)
}

describe('Compliance page', () => {
  it('says Denver only and shows the rule table version', async () => {
    renderPage()
    expect(await screen.findByText(/rule table 1.2.0-angela-2026-12-11/)).toBeInTheDocument()
    expect(screen.getByTestId('denver-only')).toHaveTextContent('do not apply in any other city')
  })

  it('classifies and names the exact credential', async () => {
    renderPage()
    fireEvent.click(await screen.findByText('Hvac Residential System'))
    fireEvent.click(screen.getByText('Classify'))
    expect(await screen.findByTestId('classification-result')).toHaveTextContent('denver-hvac-residential')
    expect(classify.mock.calls[0][0].jurisdiction).toBe('denver-co')
  })

  it('shows the audit trail with what was verified', async () => {
    renderPage()
    expect(await screen.findByText(/Checked: insurance unverified/)).toBeInTheDocument()
  })

  it('builds a job with nulls for unknown facts', () => {
    const job = buildJob({ tasks: ['roofing'], propertyType: 'townhouse', yearBuilt: '', systemTons: '3', refrigerantClass: '' })
    expect(job.year_built).toBeNull()
    expect(job.tasks[0]).toEqual({ task: 'roofing', system_tons: 3, refrigerant_equipment_class: null })
    expect(taskLabel('drywall-over-32sqft')).toBe('Drywall Over 32sqft')
  })
})
