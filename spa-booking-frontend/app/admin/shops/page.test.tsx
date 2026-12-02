import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import Page from './page';
import { api } from '@/lib/api';

jest.mock('@/components/RequireAuth', () => ({ __esModule: true, default: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
jest.mock('@/components/AdminSidebar', () => ({ __esModule: true, default: () => <div>Sidebar</div> }));
jest.mock('@/lib/api', () => ({ api: { admin: { getShops: jest.fn(), createShop: jest.fn(), updateShop: jest.fn() } } }));

const shop = { shopId: 2, shopName: 'Test Spa', address: 'Main St', phoneNumber: '0901234567', status: 'Open', openTime: '09:00', closeTime: '21:00', imageUrl: '/images/branch-shinjuku.jpg', description: 'Warm rooms.' };

beforeEach(() => {
  jest.clearAllMocks();
  (api.admin.getShops as jest.Mock).mockResolvedValue({ data: [shop] });
  (api.admin.updateShop as jest.Mock).mockResolvedValue({ data: { shopId: 2 } });
});

test('shows the branch image and saves a new image and description', async () => {
  const { container } = render(<Page />);
  expect(await screen.findByText('Test Spa')).toBeInTheDocument();
  expect(container.querySelector('img')).toHaveAttribute('src', '/images/branch-shinjuku.jpg');
  expect(screen.getByText('Warm rooms.')).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: 'Edit display' }));
  fireEvent.change(screen.getByLabelText('Image URL'), { target: { value: '/images/branch-shibuya.jpg' } });
  fireEvent.change(screen.getByLabelText('Description'), { target: { value: '' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save' }));

  await waitFor(() => expect(api.admin.updateShop).toHaveBeenCalledWith(2, { imageUrl: '/images/branch-shibuya.jpg', description: null }));
});
