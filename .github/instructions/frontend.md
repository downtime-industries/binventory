---
applyTo: "frontend/**/*"
---

# Binventory Frontend Development Guide

## Stack Overview

The Binventory frontend uses:
- **React**: For UI components and state management
- **Vite**: For build tooling and development server
- **Tailwind CSS**: For utility-first styling
- **React Query**: For data fetching and cache management
- **React Router**: For client-side routing

## Project Structure

```
frontend/
├── public/              # Static assets
├── src/
│   ├── main.tsx         # Entry point
│   ├── App.tsx          # Main application component
│   ├── api/             # API client and endpoints
│   ├── assets/          # Images, fonts, etc.
│   ├── components/      # Reusable UI components
│   │   ├── common/      # Common UI elements
│   │   ├── locations/   # Storage board and keys
│   │   ├── items/       # Item-related components
│   │   └── ui/          # Design system primitives
│   ├── context/         # React context providers
│   ├── hooks/           # Custom React hooks
│   ├── layouts/         # Page layout components
│   ├── pages/           # Page components
│   └── lib/             # Helper functions
├── index.html           # HTML entry point
├── package.json         # Dependencies and scripts
├── tailwind.config.js   # Tailwind configuration
├── postcss.config.js    # PostCSS configuration
└── vite.config.ts       # Vite configuration
```

## Key Components

### Layouts
- `MainLayout`: Sidebar (tab bar on mobile), search header, content area, item panel and new-item form
- `AuthLayout`: Sign in, register and invitation pages

### Pages
- `DashboardPage`: Totals, storage board, checked-out and recent items
- `ItemsPage`: Filterable, sortable list of every item
- `PlacesPage`: Every area with its containers
- `LocationPage`: A single area, container or bin
- `TagsPage` / `TagPage`: All tags / one tag
- `CheckedOutPage`, `MembersPage`, `MCPCredentialsPage`

### Shared Components
- `components/ui`: Design system primitives
- `components/common`: `Navigation`, `SearchBar`, `PlacePath`, `TagBadge`
- `components/items`: `ItemList`, `ItemRow`, `ItemForm`, `ItemDetailModal`
- `components/locations`: `StorageBoard`, `StorageKey`

## State Management

- **React Query**: Used for server state (data fetching, caching, mutations)
- **React Context**: Used for application state (theme, auth)
- **Custom Hooks**: Encapsulate data fetching and mutations

## Styling Guidelines

See [docs/DESIGN.md](../../docs/DESIGN.md) for tokens, colour meanings and components.

1. **Tailwind CSS**:
   - Use utility classes for styling, with the project's token colours only
   - Maintain consistent spacing, colors, and typography
   - Follow the mobile-first approach for responsive design

2. **Dark Mode**:
   - Black is the default theme, with a grey alternative
   - Use token classes (`bg-surface`, `text-muted`); they change with the theme, so `dark:` is not needed
   - Toggle theme via `ThemeContext`

3. **Component Organization**:
   - Prefer smaller, focused components
   - Use composition for complex UIs
   - Keep related components together

## Development Workflow

1. **Starting the development server**:
   ```bash
   cd frontend
   npm run dev
   ```

2. **Building for production**:
   ```bash
   npm run build
   ```

3. **Adding new features**:
   - Create or modify components in appropriate directories
   - Use existing hooks for data fetching when possible
   - Add new API client methods in `api/api.ts` if needed
   - Update routing in `App.tsx` for new pages

4. **Working with the API**:
   - All API calls should go through the `api/api.ts` module
   - Use React Query hooks for data fetching and mutations
   - Handle loading and error states appropriately

## Authentication

- JWT-based authentication via GitHub OAuth
- Token is stored in local storage
- Protected routes should redirect to login page when token is missing or invalid

## Performance Considerations

1. **Code Splitting**:
   - Lazy load routes using React.lazy and Suspense
   - Keep bundle size minimal

2. **Rendering Optimization**:
   - Memoize expensive components with React.memo
   - Use callback and memo hooks appropriately
   - Avoid unnecessary re-renders

3. **Data Fetching**:
   - Leverage React Query's caching capabilities
   - Implement pagination for large data sets
   - Use optimistic updates for mutations
