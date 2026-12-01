import { Link } from "react-router-dom";
import { usePortal } from "../portal/PortalProvider";
import { useVisibleMeRefresh } from "../hooks/useVisibleMeRefresh";
import { HomeCard } from "../components/HomeCard";
import { BackupSection } from "../components/BackupSection";
import { PageHeader, Section } from "../components/ui";
import { copy } from "../i18n/zh";

export function StoragePage() {
  const { me } = usePortal();
  useVisibleMeRefresh();
  if (!me) return null;
  const username = me.subject.username;
  return (
    <>
      <PageHeader
        title="个人磁盘"
        description="个人磁盘挂载在 /home/<用户名>；本人多个工作区共用一份容量，停止或删除工作区不会删除文件。审批、实际容量与备份状态都在本页。"
        actions={<Link className="btn btn-ghost" to="/">{copy.common.backToOverview}</Link>}
      />
      <Section title="路径" description="短用户名由服务端登记；显示名变化不会自动迁移路径。">
        <p className="mono">/home/{username}</p>
        <p className="muted small">不另发 /work；Home 不是 Scratch。CPU/GPU 资源与连接入口保持独立。</p>
      </Section>

      <HomeCard home={me.home} limitBytes={me.usage?.limits?.home_bytes ?? null} isAdmin={false} />
      <BackupSection />

      <Section title="公共数据" description="公共模型/数据目录是只读共享资源，不计入个人空间容量。">
        <dl className="definitions">
          <div className="definition"><dt>路径</dt><dd className="mono">/models · /datasets</dd></div>
          <div className="definition"><dt>访问</dt><dd>{copy.storage.readOnly}</dd></div>
          <div className="definition"><dt>版本</dt><dd>{copy.storage.versioningBody}</dd></div>
        </dl>
        <p className="quota-footnote">{copy.storage.sharedNote}</p>
      </Section>

      <Section title="停止/删除与数据" description="仅释放计算资源，个人空间文件保留。">
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th scope="col">{copy.storage.colAction}</th><th scope="col">个人空间</th><th scope="col">公共数据</th></tr></thead>
            <tbody>
              <tr><td>{copy.storage.stop}</td><td>{copy.storage.kept}</td><td>{copy.storage.unchanged}</td></tr>
              <tr><td>{copy.storage.delete}</td><td>{copy.storage.kept}</td><td>{copy.storage.unchanged}</td></tr>
              <tr><td>{copy.storage.otherNode}</td><td>同一份 Home</td><td>{copy.storage.sameVersion}</td></tr>
            </tbody>
          </table>
        </div>
        <ul className="plain-list">
          <li><strong>停止工作区：</strong>释放 CPU/内存/GPU，保留工作区定义，可再次启动。</li>
          <li><strong>删除工作区：</strong>移除工作区记录与配置、释放计算资源，个人磁盘文件保留。</li>
          <li><strong>删除个人磁盘：</strong>独立的高风险操作，会删除个人文件；门户当前不提供该操作，也不会由工作区操作触发。</li>
        </ul>
        <p className="quota-footnote">RAM、运行进程和容器可写层不承诺保留；升级/重建前请自行保存 checkpoint。个人磁盘文件保留。</p>
      </Section>
    </>
  );
}
