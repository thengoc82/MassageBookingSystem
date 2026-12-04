import { render, screen } from '@testing-library/react';
import { LocaleProvider } from '@/contexts/LocaleContext';
import LoyaltyCard from './LoyaltyCard';
import { api } from '@/lib/api';

jest.mock('@/lib/api', () => ({ api: { loyalty: { get: jest.fn() } } }));

const summary = {
  rank: 'Silver', discountPercent: 5, earnMultiplier: 1.2, rewardPoints: 500, rewardPointValue: 100,
  spendLast12Months: 12000000, nextRank: { name: 'Gold', spendNeeded: 18000000 }, expiringSoonPoints: 0,
};

test('shows rank, points and distance to the next rank', async () => {
  jest.mocked(api.loyalty.get).mockResolvedValue(summary as never);
  render(<LocaleProvider><LoyaltyCard phone="0900000000" /></LocaleProvider>);
  expect(await screen.findByTestId('loyalty-rank')).toBeInTheDocument();
  expect(screen.getByTestId('loyalty-points')).toHaveTextContent('500');
  expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '40');
});

test('renders nothing when membership cannot load', async () => {
  jest.mocked(api.loyalty.get).mockRejectedValue(new Error('down'));
  render(<LocaleProvider><LoyaltyCard phone="0900000000" /></LocaleProvider>);
  await new Promise(r => setTimeout(r, 0));
  expect(screen.queryByTestId('loyalty-card')).toBeNull();
});
