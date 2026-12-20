import { Scroll } from '@/components/layout'

/**
 * New Client: where a Client will be made from a pasted brief. For now it only says how to add one
 * by hand; a Client folder added to the clients folder shows in the sidebar.
 */
export function NewClientScreen() {
  return (
    <Scroll>
      <div className="flex flex-col gap-6 px-9 pt-8 pb-10">
        <div className="min-w-0">
          <h1 className="serif m-0 text-34">New Client</h1>
          <p className="mt-1.5 mb-0 max-w-[720px] text-14 text-fg-secondary">
            Making a Client from here comes next. For now, add the Client’s folder to the clients
            folder: it shows in the sidebar, with no restart.
          </p>
        </div>
      </div>
    </Scroll>
  )
}
