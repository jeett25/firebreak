import { Link } from 'react-router';

export function NotFoundPage({ message = 'This page does not exist.' }) {
  return (
    <div className="py-16 text-center">
      <p className="text-sm text-muted">{message}</p>
      <Link
        to="/incidents"
        className="mt-3 inline-block text-sm font-medium underline underline-offset-2"
      >
        Go to incidents
      </Link>
    </div>
  );
}

export default NotFoundPage;
