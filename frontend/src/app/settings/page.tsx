import { Metadata } from 'next';
import HomeClient from '../home-client';

export const metadata: Metadata = {
  title: 'SQLArena · Cấu hình hệ thống',
  description: 'Thiết lập tham số vận hành hệ thống SQLArena PostgreSQL 17 dành riêng cho Quản trị viên',
};

export default function SettingsPage() {
  return <HomeClient routeSection="settings" />;
}
