import React from 'react';
import { Navigate } from 'react-router-dom';
import { useApp } from '../../context/AppContext';
import type { UserRole } from '../../i18n';

interface RequireRoleProps {
  allowed: UserRole[];
  children: React.ReactNode;
}

export const RequireRole: React.FC<RequireRoleProps> = ({ allowed, children }) => {
  const { state } = useApp();
  if (!allowed.includes(state.role)) {
    return <Navigate to="/dashboard" replace />;
  }
  return <>{children}</>;
};
