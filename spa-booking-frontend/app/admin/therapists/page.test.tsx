import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import Page from './page';
import { api } from '@/lib/api';

jest.mock('@/components/RequireAuth', () => ({ __esModule: true, default: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
jest.mock('@/components/AdminSidebar', () => ({ __esModule: true, default: () => <div>Sidebar</div> }));
jest.mock('@/lib/api', () => ({ api: { admin: {
  getShops: jest.fn(), getTherapists: jest.fn(), getCourses: jest.fn(),
  createTherapist: jest.fn(), updateTherapist: jest.fn(), updateTherapistQualifications: jest.fn(),
} } }));

const therapist = {
  therapistId: 4, name: 'Anna', gender: 'Female', status: 'active', username: 'anna', phoneNumber: '0901000001',
  employeeCode: 'NV001', photoUrl: null, experienceYears: 3, specialties: 'Head spa', languages: 'English', bio: 'Calm.', courseIds: [1],
};

beforeEach(() => {
  jest.clearAllMocks();
  (api.admin.getShops as jest.Mock).mockResolvedValue({ data: [{ shopId: 2, shopName: 'Test Spa' }] });
  (api.admin.getTherapists as jest.Mock).mockResolvedValue({ data: [therapist] });
  (api.admin.getCourses as jest.Mock).mockResolvedValue({ data: [{ courseId: 1, courseName: 'Main Massage' }] });
  (api.admin.updateTherapist as jest.Mock).mockResolvedValue({ data: therapist });
  (api.admin.updateTherapistQualifications as jest.Mock).mockResolvedValue({ data: {} });
  (api.admin.createTherapist as jest.Mock).mockResolvedValue({ data: { therapistId: 9 } });
});

test('edits the staff profile fields through the therapist update endpoint', async () => {
  render(<Page />);
  fireEvent.click(await screen.findByRole('button', { name: 'Edit profile' }));
  const form = screen.getByRole('form', { name: 'Edit profile' });
  expect(form).toBeInTheDocument();

  fireEvent.change(screen.getByLabelText('Photo URL'), { target: { value: '/images/staff/anna.jpg' } });
  fireEvent.change(screen.getByLabelText('Languages'), { target: { value: 'Vietnamese, English' } });
  fireEvent.change(screen.getByLabelText('Employee code'), { target: { value: 'NV009' } });
  fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'inactive' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save profile' }));

  await waitFor(() => expect(api.admin.updateTherapist).toHaveBeenCalledWith(4, expect.objectContaining({
    photoUrl: '/images/staff/anna.jpg', languages: 'Vietnamese, English', employeeCode: 'NV009', status: 'inactive', bio: 'Calm.',
  })));
  expect((api.admin.updateTherapist as jest.Mock).mock.calls[0][1]).not.toHaveProperty('password');
});

test('shows the backend validation message when saving fails', async () => {
  (api.admin.updateTherapist as jest.Mock).mockRejectedValue(new Error('employeeCode is already in use'));
  render(<Page />);
  fireEvent.click(await screen.findByRole('button', { name: 'Edit profile' }));
  fireEvent.click(screen.getByRole('button', { name: 'Save profile' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('employeeCode is already in use');
});

test('still saves course qualifications and creates staff with profile fields', async () => {
  render(<Page />);
  fireEvent.click(await screen.findByRole('button', { name: 'Save qualifications' }));
  await waitFor(() => expect(api.admin.updateTherapistQualifications).toHaveBeenCalledWith(2, 4, expect.objectContaining({ courseIds: [1], experienceYears: 3 })));

  fireEvent.change(screen.getByPlaceholderText('Name'), { target: { value: 'Lan' } });
  fireEvent.change(screen.getByPlaceholderText('Username (login)'), { target: { value: 'lan' } });
  fireEvent.change(screen.getByPlaceholderText('Password'), { target: { value: 'secret123' } });
  fireEvent.change(screen.getByPlaceholderText('Employee code'), { target: { value: 'NV010' } });
  fireEvent.change(screen.getAllByPlaceholderText('Years of experience')[0], { target: { value: '2' } });
  fireEvent.click(screen.getByRole('button', { name: 'Create Therapist' }));
  await waitFor(() => expect(api.admin.createTherapist).toHaveBeenCalledWith(2, expect.objectContaining({
    name: 'Lan', username: 'lan', employeeCode: 'NV010', experienceYears: 2,
  })));
});
