"""Add the lab dashboard to a clean Coder v2.38.7 checkout."""
from pathlib import Path
import argparse
import shutil

HERE = Path(__file__).resolve().parent


def insert(root, name, marker, content):
    file = root / name
    text = file.read_text()
    if text.count(marker) != 1 or content in text:
        raise ValueError(f"{name}: expected an unpatched Coder v2.38.7 source")
    file.write_text(text.replace(marker, marker + content, 1))


def integrate(root):
    for source, destination in (
        ("cluster.go", "coderd/labcluster/cluster.go"),
        ("allocation.go", "coderd/labcluster/allocation.go"),
        ("telemetry.go", "coderd/labcluster/telemetry.go"),
        ("cluster_test.go", "coderd/labcluster/cluster_test.go"),
        ("ClusterPage.tsx", "site/src/pages/ClusterPage/ClusterPage.tsx"),
    ):
        target = root / destination
        if target.exists():
            raise ValueError(f"{destination} is already present")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HERE / "src" / source, target)

    collector = root / "cmd/lab-node-telemetry"
    collector.mkdir(parents=True)
    shutil.copyfile(HERE / "collector/main.go", collector / "main.go")

    coderd = "coderd/coderd.go"
    insert(root, coderd, '\t"net/url"\n', '\t"os"\n')
    insert(root, coderd, '\t"github.com/coder/coder/v2/coderd/httpmw/loggermw"\n',
        '\t"github.com/coder/coder/v2/coderd/labcluster"\n')
    file = root / coderd
    content = file.read_text()
    marker = '\tapi.WorkspaceAppsProvider = workspaceapps.NewDBTokenProvider(\n'
    browser_url = '''	browserAccessURL := options.AccessURL
	if value := os.Getenv("LAB_CODER_BROWSER_URL"); value != "" {
		parsed, err := url.Parse(value)
		if err != nil || parsed.Scheme != "https" || parsed.Hostname() == "" || parsed.User != nil ||
			(parsed.Path != "" && parsed.Path != "/") || parsed.RawQuery != "" || parsed.Fragment != "" {
			panic("LAB_CODER_BROWSER_URL must be an HTTPS origin")
		}
		browserAccessURL = parsed
	}

'''
    assert content.count(marker) == 1
    content = content.replace(marker, browser_url + marker, 1)
    start = content.index(marker)
    end = content.index('\n\tf := appearance.', start)
    provider = content[start:end]
    provider = provider.replace('\t\toptions.AccessURL,', '\t\tbrowserAccessURL,')
    content = content[:start] + provider + content[end:]
    content = content.replace('DashboardURL:  api.AccessURL,\n\t\tAccessURL:     api.AccessURL,',
                              'DashboardURL:  browserAccessURL,\n\t\tAccessURL:     browserAccessURL,', 1)
    start = content.index('apiKeyMiddlewareRedirect := httpmw.ExtractAPIKeyMW')
    end = content.index('// Same as the first', start)
    redirect = content[start:end].replace('AccessURL:                     options.AccessURL,',
                                         'AccessURL:                     browserAccessURL,')
    file.write_text(content[:start] + redirect + content[end:])
    app_host = root / "coderd/workspaceapps.go"
    content = app_host.read_text()
    marker = 'appurl.SubdomainAppHost(api.AppHostname, api.AccessURL)'
    assert content.count(marker) == 1
    app_host.write_text(content.replace(marker, 'appurl.SubdomainAppHost(api.AppHostname, api.workspaceAppServer.DashboardURL)'))
    primary_proxy = root / "coderd/workspaceproxies.go"
    content = primary_proxy.read_text()
    assert content.count(marker) == 1
    primary_proxy.write_text(content.replace(marker, 'appurl.SubdomainAppHost(api.AppHostname, api.workspaceAppServer.DashboardURL)'))
    insert(root, "coderd/workspaceapps/db.go", 'import (\n', '\t"os"\n')
    insert(root, "coderd/workspaceapps/db.go", '\tsharingLevel := dbReq.AppSharingLevel\n', '''
	if accessMethod == AccessMethodSubdomain && os.Getenv("LAB_CODER_BROWSER_URL") != "" {
		if roles == nil || dbReq.Workspace.OwnerID.String() != roles.ID {
			return false, warnings, nil
		}
		sharingLevel = database.AppSharingLevelOwner
	}
''')
    insert(root, "coderd/workspaceagentportshare.go", '\tportSharer := *api.PortSharer.Load()\n', '''
	if os.Getenv("LAB_CODER_BROWSER_URL") != "" {
		httpapi.Write(ctx, rw, http.StatusForbidden, codersdk.Response{Message: "Workspace port previews are private."})
		return
	}
''')
    insert(root, "coderd/workspaceagentportshare.go", 'import (\n', '\t"os"\n')
    insert(root, coderd, '\t\tr.Get("/buildinfo", buildInfoHandler(buildInfo))\n', '''
		var cluster *labcluster.Reader
		if os.Getenv("LAB_CLUSTER_DASHBOARD") == "1" {
			var err error
			cluster, err = labcluster.InCluster(os.Getenv("LAB_CLUSTER_GPU_MODEL_LABEL"), os.Getenv("LAB_CLUSTER_COMPUTE_LABEL"))
			if err != nil {
				api.Logger.Warn(context.Background(), "cannot initialize the lab cluster dashboard")
			}
		}
		r.With(apiKeyMiddleware, httpmw.NoStore).Get("/lab/cluster", func(rw http.ResponseWriter, request *http.Request) {
			if cluster == nil {
				httpapi.Write(request.Context(), rw, http.StatusServiceUnavailable, codersdk.Response{Message: "Cluster dashboard is unavailable."})
				return
			}
			snapshot, err := cluster.Snapshot(request.Context())
			if err != nil {
				httpapi.Write(request.Context(), rw, http.StatusServiceUnavailable, codersdk.Response{Message: "Cluster snapshot is unavailable."})
				return
			}
			httpapi.Write(request.Context(), rw, http.StatusOK, snapshot)
		})
''')

    router = "site/src/router.tsx"
    insert(root, router, 'const NotFoundPage = lazy(() => import("./pages/NotFoundPage/NotFoundPage"));\n',
        'const ClusterPage = lazy(() => import("./pages/ClusterPage/ClusterPage"));\n')
    insert(root, router, '\t\t\t\t\t<Route path="/workspaces" element={<WorkspacesPage />} />\n',
        '\t\t\t\t\t<Route path="/cluster" element={<ClusterPage />} />\n')
    insert(root, "site/src/modules/dashboard/Navbar/NavbarView.tsx",
        '\t\t\t\tTemplates\n\t\t\t</NavLink>\n', '''
			<NavLink
				className={({ isActive }) =>
					cn(linkStyles.default, { [linkStyles.active]: isActive })
				}
				to="/cluster"
			>
				Cluster
			</NavLink>
'''.lstrip("\n"))
    insert(root, "site/src/modules/dashboard/Navbar/MobileMenu.tsx",
        '\t\t\t\t\t<Link to="/templates">Templates</Link>\n\t\t\t\t</DropdownMenuItem>\n', '''
				<DropdownMenuItem asChild className={itemStyles.default}>
					<Link to="/cluster">Cluster</Link>
				</DropdownMenuItem>
'''.lstrip("\n"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    integrate(parser.parse_args().checkout)
