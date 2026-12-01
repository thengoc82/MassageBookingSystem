/** Tailwind classes for a booking status badge on the warm spa theme. */
export function statusBadgeClass(status: string): string {
  switch (status) {
    case 'Booked': return 'bg-bronze-soft text-bronze-deep';
    case 'CheckedIn': return 'bg-free-soft text-free';
    case 'CheckedOut': return 'bg-off text-ink-soft';
    case 'Cancelled': return 'bg-booked-soft text-booked-deep';
    default: return 'bg-off text-ink-soft';
  }
}
