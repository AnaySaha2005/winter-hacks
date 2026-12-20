import toast, { resolveValue, Toaster } from 'react-hot-toast'

export default function Notifications() {
  return (
    <Toaster
      position="top-right"
      gutter={10}
      containerStyle={{ top: 'max(1rem, env(safe-area-inset-top))' }}
      toastOptions={{
        duration: 4500,
        removeDelay: 180,
        error: { duration: 6500 },
      }}
    >
      {(notification) => (
        <div className="app-toast" data-visible={notification.visible} data-kind={notification.type}>
          <span className="app-toast-icon" aria-hidden="true">{notification.type === 'error' ? '!' : '✓'}</span>
          <span className="app-toast-message" role={notification.type === 'error' ? 'alert' : 'status'}
            aria-live={notification.type === 'error' ? 'assertive' : 'polite'} aria-atomic="true">
            {resolveValue(notification.message, notification)}
          </span>
          <button type="button" className="app-toast-close" aria-label="Dismiss notification"
            onClick={() => toast.dismiss(notification.id)}>×</button>
        </div>
      )}
    </Toaster>
  )
}
