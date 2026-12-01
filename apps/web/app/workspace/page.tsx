import { Suspense } from 'react';
import Workspace from './workspace';
import './workspace.css';

export const metadata = { title: 'Makerspace workspace | LabLock' };

export default function Page() {
  return <Suspense fallback={<div className="page-wrap" aria-busy="true">Loading your workspace…</div>}><Workspace /></Suspense>;
}
