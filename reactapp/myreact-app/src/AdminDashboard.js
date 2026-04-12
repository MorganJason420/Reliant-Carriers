import { useEffect, useState } from "react";

function AdminDashboard() {
  const [data, setData] = useState(null);

  useEffect(() => {
    fetch("/api/hello/")  // Django API endpoint
      .then(res => res.json())
      .then(data => setData(data.message))
      .catch(err => console.error(err));
  }, []);

  return (
    <div>
      <h1>Admin Dashboard</h1>
      <p>{data}</p>
    </div>
  );
}
export default AdminDashboard