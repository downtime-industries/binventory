import { ButtonLink, PageHeader } from '../components/ui';

const NotFoundPage = () => (
  <>
    <PageHeader title="Nothing lives here" description="This page doesn't exist, or it has moved." />
    <ButtonLink to="/">go to dashboard</ButtonLink>
  </>
);

export default NotFoundPage;
