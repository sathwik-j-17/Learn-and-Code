import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const studyChat = vi.fn()
const chatWithItem = vi.fn()

vi.mock('../../api/client', () => ({
  ApiError: class extends Error {
    status = 0
  },
  chatWithItem: (...args: unknown[]) => chatWithItem(...args),
  studyChat: (...args: unknown[]) => studyChat(...args),
}))

const { ChatPane } = await import('./ChatPane')

describe('ChatPane in library (study) mode', () => {
  beforeEach(() => {
    studyChat.mockReset()
    chatWithItem.mockReset()
  })

  it('asks the library endpoint and shows cited sources', async () => {
    const user = userEvent.setup()
    studyChat.mockResolvedValue({
      item_id: null,
      reply: { role: 'assistant', content: 'LoRA trains small adapters [1].' },
      model: 'mock',
      context_chunks: 1,
      scope: 'in',
      mode: 'library',
      sources: [
        { n: 1, item_id: 'a', title: 'LoRA explained', url: 'https://e.com/lora', source_name: 'HF Blog' },
      ],
    })
    render(<ChatPane />)
    expect(screen.getByText('Study assistant')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Ask the study assistant'), 'What is LoRA?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText('LoRA trains small adapters [1].')).toBeInTheDocument()
    const link = screen.getByRole('link', { name: /LoRA explained/ })
    expect(link).toHaveAttribute('href', 'https://e.com/lora')
    expect(studyChat).toHaveBeenCalledWith([{ role: 'user', content: 'What is LoRA?' }])
    expect(chatWithItem).not.toHaveBeenCalled()
  })

  it('labels general-knowledge paragraphs', async () => {
    const user = userEvent.setup()
    studyChat.mockResolvedValue({
      item_id: null,
      reply: { role: 'assistant', content: 'General knowledge: decorators wrap functions.' },
      model: 'mock',
      context_chunks: 0,
      sources: [],
    })
    render(<ChatPane />)
    await user.type(screen.getByLabelText('Ask the study assistant'), 'Python decorators?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText('General knowledge')).toBeInTheDocument()
    expect(screen.getByText('decorators wrap functions.')).toBeInTheDocument()
    expect(screen.queryByLabelText('Sources')).toBeNull()
  })
})
