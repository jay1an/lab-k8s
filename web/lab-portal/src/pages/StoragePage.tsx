import { Link } from "react-router-dom";
import { usePortal } from "../portal/PortalProvider";
import { HomeCard } from "../components/HomeCard";
import { BackupSection } from "../components/BackupSection";
import { PageHeader, Section } from "../components/ui";
import { copy } from "../i18n/zh";

export function StoragePage() {
  const { me } = usePortal();
  if (!me) return null;
  const username = me.subject.username;
  return (
    <>
      <PageHeader
        title="个人磁盘"
        description="Home 与个人 SSD 已合并为一份共享空间；本人多个工作区共用容量，停止或删除工作区不会删除文件。审批、实际容量与备份状态都在本页。"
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
        <p className="quota-footnote">训练进程内存和未保存状态不会保留；升级/重建前请自行保存 checkpoint。Home 文件保留。</p>
      </Section>
    </>
  );
}
