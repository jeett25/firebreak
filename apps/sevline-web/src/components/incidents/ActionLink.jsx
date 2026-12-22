import { Link } from 'react-router';
import { Button } from '../../ui/Button.jsx';

/**
 * A navigation action that looks like a button but is a real link, so it can be
 * middle-clicked, copied and opened in a new tab. Keeping the element a link rather
 * than a button with an onClick is what makes those browser behaviours work at all.
 */
export function ActionLink({ to, variant = 'primary', size = 'md', className, children }) {
  return (
    <Button asChild variant={variant} size={size} className={className}>
      <Link to={to}>{children}</Link>
    </Button>
  );
}
