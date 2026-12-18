import React from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';

interface State {
  hasError: boolean;
  message: string;
}

export class AppErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error?.message || 'Unexpected rendering error.' };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen bg-slate-50 flex items-center justify-center p-6">
          <div className="max-w-md w-full bg-white rounded-2xl border border-red-200 p-6 shadow-sm space-y-4 text-center">
            <AlertTriangle className="w-10 h-10 text-red-500 mx-auto" aria-hidden="true" />
            <h1 className="text-lg font-bold text-slate-900">Control Tower View Interrupted</h1>
            <p className="text-xs text-slate-600">{this.state.message}</p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#0B1530] text-white text-xs font-semibold hover:bg-slate-800"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Reload Control Tower
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
