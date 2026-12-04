import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LocaleProvider } from '@/contexts/LocaleContext';
import Page from './page';
import { api } from '@/lib/api';

jest.mock('@/components/RequireAuth', () => ({ __esModule: true, default: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
jest.mock('@/components/AdminSidebar', () => ({ __esModule: true, default: () => null }));
jest.mock('@/lib/api', () => ({ api: { admin: { getBankTransactions: jest.fn() } } }));

test('lists bank transfers and filters the ones needing attention', async () => {
  jest.mocked(api.admin.getBankTransactions).mockResolvedValue({ data: [
    { id: 1, amount: 500000, content: 'BK202612040001', result: 'unmatched', bankReference: 'FT1', transactionTime: '2026-12-04 10:00:00' },
  ] } as never);
  render(<LocaleProvider><Page /></LocaleProvider>);
  expect(await screen.findByText('BK202612040001')).toBeInTheDocument();
  expect(api.admin.getBankTransactions).toHaveBeenCalledWith('');
  fireEvent.click(screen.getByRole('button', { name: /no matching bill|không khớp/i }));
  await waitFor(() => expect(api.admin.getBankTransactions).toHaveBeenCalledWith('unmatched'));
});
