import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import Page from './page';
import { api } from '@/lib/api';

jest.mock('@/components/RequireAuth', () => ({ __esModule: true, default: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
jest.mock('@/components/AdminSidebar', () => ({ __esModule: true, default: () => <div>Sidebar</div> }));
jest.mock('@/lib/api', () => ({ api: { admin: {
  getShops: jest.fn(), getBeds: jest.fn(), createBed: jest.fn(), updateBed: jest.fn(), deleteBed: jest.fn(),
} } }));

const bed = { bedId: 5, shopId: 2, name: 'Bed 1', status: 'active' };

beforeEach(() => {
  jest.clearAllMocks();
  (api.admin.getShops as jest.Mock).mockResolvedValue({ data: [{ shopId: 2, shopName: 'Test Spa' }] });
  (api.admin.getBeds as jest.Mock).mockResolvedValue({ data: [bed] });
  (api.admin.createBed as jest.Mock).mockResolvedValue({ data: { ...bed, bedId: 6, name: 'Bed 2' } });
  (api.admin.updateBed as jest.Mock).mockResolvedValue({ data: bed });
  (api.admin.deleteBed as jest.Mock).mockResolvedValue({});
});

test('lists beds for the selected shop and adds a new one', async () => {
  render(<Page />);
  const list = await screen.findByRole('region', { name: 'Bed list' });
  expect(await within(list).findByText('Bed 1')).toBeInTheDocument();
  expect(api.admin.getBeds).toHaveBeenCalledWith(2);

  fireEvent.change(screen.getByLabelText('Bed name'), { target: { value: '  Bed 2 ' } });
  fireEvent.click(screen.getByRole('button', { name: 'Add bed' }));
  await waitFor(() => expect(api.admin.createBed).toHaveBeenCalledWith(2, { name: 'Bed 2' }));
  await waitFor(() => expect(api.admin.getBeds).toHaveBeenCalledTimes(2));
});

test('renames and deactivates a bed', async () => {
  render(<Page />);
  const list = await screen.findByRole('region', { name: 'Bed list' });
  await within(list).findByText('Bed 1');

  fireEvent.click(within(list).getByRole('button', { name: 'Rename' }));
  fireEvent.change(within(list).getByLabelText('Bed name'), { target: { value: 'Window bed' } });
  fireEvent.click(within(list).getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(api.admin.updateBed).toHaveBeenCalledWith(5, { name: 'Window bed' }));

  fireEvent.click(await within(list).findByRole('button', { name: 'Deactivate' }));
  await waitFor(() => expect(api.admin.updateBed).toHaveBeenCalledWith(5, { status: 'inactive' }));
});

test('shows the backend message when a bed with history cannot be deleted', async () => {
  jest.spyOn(window, 'confirm').mockReturnValue(true);
  (api.admin.deleteBed as jest.Mock).mockRejectedValue(new Error('Bed has booking history; set it inactive instead'));
  render(<Page />);
  const list = await screen.findByRole('region', { name: 'Bed list' });
  fireEvent.click(await within(list).findByRole('button', { name: 'Delete' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Bed has booking history');
});
