import { Component } from 'react';

export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidCatch(error, errorInfo) {
    console.error('ErrorBoundary caught an error:', error, errorInfo);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="luxury-card p-8 text-center">
          <p className="text-sm text-luxury-ink mb-2">Something went wrong.</p>
          <button
            onClick={() => this.setState({ hasError: false })}
            className="text-xs text-luxury-bronze hover:text-luxury-ink transition-colors underline"
          >
            Try again
          </button>
        </div>
      );
    }

    return this.props.children;
  }
}
