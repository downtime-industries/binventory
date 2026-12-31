import { ReactNode } from 'react';
import { Dialog } from '@headlessui/react';
import { XMarkIcon } from '@heroicons/react/24/outline';
import { IconButton } from './Button';

interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  children: ReactNode;
}

const Modal = ({ open, onClose, title, children }: ModalProps) => (
  <Dialog open={open} onClose={onClose} className="fixed inset-0 z-50 overflow-y-auto">
    <div className="flex min-h-full items-end justify-center sm:items-start sm:px-4 sm:py-16">
      <Dialog.Overlay className="fixed inset-0 bg-black/75" />
      <div className="relative w-full max-w-2xl rounded-t-lg border border-control bg-surface sm:rounded-lg">
        <div className="flex items-start justify-between gap-4 border-b py-2 pl-5 pr-2">
          <Dialog.Title className="min-w-0 break-words py-2 text-title font-normal">{title}</Dialog.Title>
          <IconButton label="Close" icon={XMarkIcon} onClick={onClose} />
        </div>
        {children}
      </div>
    </div>
  </Dialog>
);

export default Modal;
