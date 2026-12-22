import { Dialog, DialogBody, DialogContent } from '../ui/Dialog.jsx';
import { Kbd } from '../ui/Kbd.jsx';

const GROUPS = [
  {
    title: 'Global',
    items: [
      [['⌘', 'K'], 'Command palette'],
      [['?'], 'This list'],
      [['g', 'i'], 'Go to incidents'],
      [['c'], 'Report an incident'],
      [['t'], 'Toggle theme'],
    ],
  },
  {
    title: 'Incident list',
    items: [
      [['j'], 'Next incident'],
      [['k'], 'Previous incident'],
      [['↵'], 'Open the selected incident'],
      [['/'], 'Focus search'],
    ],
  },
];

export function ShortcutsDialog({ open, onOpenChange }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Keyboard shortcuts" width="md">
        <DialogBody className="grid gap-5">
          {GROUPS.map((group) => (
            <section key={group.title} className="grid gap-1.5">
              <h3 className="meta">{group.title}</h3>
              {group.items.map(([keys, label]) => (
                <div key={label} className="flex items-center justify-between gap-6 py-0.5">
                  <span className="text-sm text-muted">{label}</span>
                  <span className="flex gap-1">
                    {keys.map((key) => (
                      <Kbd key={key}>{key}</Kbd>
                    ))}
                  </span>
                </div>
              ))}
            </section>
          ))}
        </DialogBody>
      </DialogContent>
    </Dialog>
  );
}
