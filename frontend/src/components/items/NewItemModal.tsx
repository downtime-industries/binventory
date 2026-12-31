import { useNavigate, useSearchParams } from 'react-router-dom';
import { useToast } from '../../context/ToastContext';
import { useOverlayLinks } from '../../lib/links';
import { Modal } from '../ui';
import ItemForm from './ItemForm';

// Opens over any page via ?new=1; area/container/bin parameters pre-fill the
// place, so "add item here" on a bin already knows where "here" is.
const NewItemModal = () => {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const showToast = useToast();
  const { closeLink } = useOverlayLinks();
  const close = () => navigate(closeLink());

  return (
    <Modal open={params.has('new')} onClose={close} title="add item">
      <ItemForm
        defaultPlace={{
          area: params.get('area') ?? '',
          container: params.get('container') ?? '',
          bin: params.get('bin') ?? '',
        }}
        onSubmit={(item, photoFailed) => {
          close();
          showToast(photoFailed ? `Added ${item.name}, but its photo couldn't be saved` : `Added ${item.name}`);
        }}
        onCancel={close}
      />
    </Modal>
  );
};

export default NewItemModal;
