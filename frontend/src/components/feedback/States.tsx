/**
 * Loading, error and empty states.
 *
 * Centralised because the brief requires clear loading and error states
 * everywhere, and because an error must always say what failed and whether
 * retrying is worth the user's time. `ApiError.retryable` comes straight from
 * the backend, which knows the difference between "PubChem is busy" and "that
 * compound does not exist".
 */
import type { ApiError } from '../../api/client'

export function Loading({ what = 'data' }: { what?: string }) {
  return (
    <div className="flex items-center gap-3 rounded border border-navy-200 bg-white px-4 py-6 text-sm text-navy-500">
      <span className="h-3 w-3 animate-pulse rounded-full bg-accent-500" />
      Loading {what}…
    </div>
  )
}

export function ErrorState({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  return (
    <div className="rounded border border-red-200 bg-red-50 px-4 py-4">
      <p className="text-sm font-medium text-red-900">{error.message}</p>
      <p className="mt-1 font-mono text-xs text-red-700">{error.code}</p>
      {error.retryable && onRetry && (
        <button
          onClick={onRetry}
          className="mt-3 rounded bg-red-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-red-800"
        >
          Try again
        </button>
      )}
    </div>
  )
}

export function EmptyState({ message }: { message: string }) {
  return (
    <div className="rounded border border-dashed border-navy-300 bg-white px-4 py-8 text-center text-sm text-navy-500">
      {message}
    </div>
  )
}
